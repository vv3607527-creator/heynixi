"""Reviewable local plans. Model output can only select the actions defined here."""

from __future__ import annotations
from dataclasses import dataclass, replace
import json
import re
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QHBoxLayout, QListWidget, QPlainTextEdit, QPushButton, QVBoxLayout
from localvoice.commands import parse_command, IntentKind
from localvoice.llm import LocalLlmClient, llm_status
from localvoice.notch_tools import web_action
from localvoice.ui.background import Background
from localvoice.ui.widgets import heading, muted

ACTIONS = ("note", "todo", "timer", "remind", "open", "search", "draft", "find")
SYSTEM = """Convert the user's job to a short JSON array. Each array item is one step.
Each object must have exactly two strings: action, value. Do not answer in prose.
Actions:
- todo adds one item to the list, value is its name.
- note saves the text in value.
- timer starts a countdown, value is duration with units.
- remind sets a reminder, value includes the task and relative time.
- open runs one permitted application, value is its exact name.
- search searches Google for value.
- find searches filenames for value.
- draft generates text using the writing prompt in value.
Examples:
User: Add tea to my shopping list and set a timer for 7 minutes
[{"action":"todo","value":"tea"},{"action":"timer","value":"7 minutes"}]
User: Take a note that the delivery arrived. Remind me to check it in 2 hours.
[{"action":"note","value":"The delivery arrived."},{"action":"remind","value":"check it in 2 hours"}]
User: Find my resume then draft an email requesting a meeting
[{"action":"find","value":"resume"},{"action":"draft","value":"Write an email requesting a meeting"}]
Use one to eight steps. Only propose what the user requested. Do not issue shell commands.
Return [] for unsupported requests. The user reviews all steps. Permitted apps: """


@dataclass(frozen=True)
class Step:
    action: str
    value: str
    target: str = ""

    @property
    def label(self):
        return f"{self.action.title()}    {self.value}"


def validate(raw, apps):
    if not isinstance(raw, list) or not 1 <= len(raw) <= 8:
        raise ValueError("Choose a job with one to eight supported steps.")
    plan = []
    for item in raw:
        if (
            not isinstance(item, dict)
            or set(item) != {"action", "value"}
            or item["action"] not in ACTIONS
        ):
            raise ValueError("A step is unsupported. Try a different description.")
        action, value = item["action"], item["value"]
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= 1500 or "\0" in value:
            raise ValueError("Every step needs a short, nonempty value.")
        value = " ".join(value.split())
        target = ""
        if action == "open":
            target = next(
                (
                    a.id
                    for a in apps
                    if a.enabled and value.casefold() in (a.label.casefold(), a.id.casefold())
                ),
                "",
            )
            if not target:
                raise ValueError(f"{value} is not enabled under Allowed apps.")
        elif action == "timer" and not parse_command("timer " + value).seconds:
            raise ValueError("Use a timer duration like 15 minutes.")
        elif action == "remind" and not parse_command("remind me to " + value).due_at:
            raise ValueError("Include the reminder time, like stretch in 30 minutes.")
        elif action == "search":
            target = web_action("search google for " + value)
            if not target:
                raise ValueError("Enter a search term.")
        plan.append(Step(action, value, target))
    return plan


def parse_result(text, apps):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    return validate(json.loads(text), apps)


def manual_plan(text, apps):
    steps = []
    for part in re.split(
        r"\n+|\s+(?:and then|then)\s+|;\s*|\s+and\s+(?=(?:add|open|set|start|take|write|draft|search|find|remind)\s)",
        text,
        flags=re.I,
    ):
        part = part.strip()
        if not part:
            continue
        intent = parse_command(part)
        kind = {
            IntentKind.NOTE_ADD: "note",
            IntentKind.TODO_ADD: "todo",
            IntentKind.OPEN_APP: "open",
            IntentKind.TIMER: "timer",
            IntentKind.FILE_SEARCH: "find",
            IntentKind.DRAFT: "draft",
        }.get(intent.kind)
        value = intent.text
        if re.match(r"^search ", part, re.I):
            kind, value = "search", part[7:]
        if not kind:
            m = re.fullmatch(
                r"(note|todo|open|timer|find|search|remind|write|draft)(?:\s+me to)?[: ]+(.+)", part, re.I
            )
            if not m:
                raise ValueError("Try one step per line, or use Plan with AI.")
            kind, value = m[1].lower(), m[2]
            if kind == "write":
                kind = "draft"
        steps.append({"action": kind, "value": value})
    return validate(steps, apps)


class AgentDialog(QDialog):
    def __init__(self, window, prompt=""):
        super().__init__(window)
        self.win = window
        self.setWindowTitle("Nixi · Agent")
        self.resize(624, 552)
        self.plan = []
        self.running = False
        self.job = Background(self)
        self.job.success.connect(self.receive)
        self.job.failure.connect(self.fail)
        self.next = QTimer(self, singleShot=True, interval=500)
        self.next.timeout.connect(self.advance)
        self.wait = QTimer(self, singleShot=True, interval=6500)
        self.wait.timeout.connect(lambda: self.status.setText("Still working on it…"))
        self.deadline = QTimer(self, singleShot=True)
        self.deadline.timeout.connect(lambda: self.fail("Your model took too long. Try a shorter job."))
        box = QVBoxLayout(self)
        box.setContentsMargins(22, 20, 22, 18)
        box.setSpacing(12)
        box.addWidget(heading("Agent"))
        box.addWidget(
            muted(
                "Describe a job for your local AI, or write one command per line. Review each step before running it."
            )
        )
        self.prompt = QPlainTextEdit()
        self.prompt.setPlaceholderText(
            "Open Calculator\nAdd coffee to my list\nSet a timer for 10 minutes"
        )
        self.prompt.setPlainText(prompt)
        self.prompt.setFixedHeight(110)
        self.prompt.textChanged.connect(self.invalidate)
        box.addWidget(self.prompt)
        buttons = QHBoxLayout()
        self.manual = QPushButton("Preview steps")
        self.manual.clicked.connect(self.preview)
        self.ai = QPushButton("Plan with AI")
        self.ai.clicked.connect(self.generate)
        for btn in (self.manual, self.ai):
            buttons.addWidget(btn)
        box.addLayout(buttons)
        self.rows = QListWidget()
        self.rows.setWordWrap(True)
        self.rows.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        box.addWidget(self.rows, 1)
        self.status = muted(
            "Supports notes, to-dos, timers, reminders, apps, web searches, drafts and file searches."
        )
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        box.addWidget(self.status)
        actions = QHBoxLayout()
        self.stop = QPushButton("Stop")
        self.stop.clicked.connect(self.cancel)
        self.stop.setEnabled(False)
        self.run_btn = QPushButton("Run plan")
        self.run_btn.setProperty("role", "primary")
        self.run_btn.setEnabled(False)
        self.run_btn.clicked.connect(self.start)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        actions.addWidget(close)
        actions.addStretch()
        actions.addWidget(self.stop)
        actions.addWidget(self.run_btn)
        box.addLayout(actions)
        if prompt:
            self.preview()

    def invalidate(self):
        self.plan = []
        self.rows.clear()
        self.run_btn.setEnabled(False)

    def preview(self):
        self.invalidate()
        try:
            self.show_plan(manual_plan(self.prompt.toPlainText(), self.win.config.apps))
        except ValueError as e:
            self.status.setText(str(e))

    def show_plan(self, plan):
        self.plan = plan
        self.rows.clear()
        for i, step in enumerate(plan):
            self.rows.addItem(f"{i + 1}    {step.label}")
            self.rows.item(i).setToolTip(step.label)
        self.status.setText(
            "Review the steps. Web searches open Google in your browser. Drafts appear here and in the workspace."
        )
        self.busy(False)

    def busy(self, active):
        self.running = active
        self.stop.setEnabled(active)
        self.prompt.setReadOnly(active)
        self.run_btn.setEnabled(not active and bool(self.plan))
        self.manual.setEnabled(not active)
        self.ai.setEnabled(not active)
        if not active:
            self.wait.stop()
            self.deadline.stop()

    def generate(self):
        self.invalidate()
        cfg = self.win.config.llm
        if not llm_status(cfg).configured:
            self.status.setText("Choose a model in Settings → Setup or connect one in Local AI.")
            return
        request = self.prompt.toPlainText().strip()
        if not request:
            self.status.setText("What should the agent do?")
            return
        self.busy(True)
        self.status.setText("Planning on this PC…")
        names = [a.label for a in self.win.config.apps if a.enabled]
        client = LocalLlmClient(replace(cfg, system_prompt=SYSTEM + json.dumps(names)))
        self.call(client, request)

    def call(self, client, request):
        self.wait.start()
        self.deadline.start(1000 * min(150, client.config.timeout_seconds + 2))

        def generate(progress, cancel):
            client.cancel = cancel
            return client.draft(request)

        self.job.start(generate)

    def receive(self, result):
        self.wait.stop()
        self.deadline.stop()
        if not self.plan:
            try:
                self.show_plan(parse_result(result, self.win.config.apps))
            except (ValueError, TypeError, RecursionError) as e:
                self.fail(f"Could not use the proposed plan. {e}")
        else:
            self.win._add_message("assistant", result)
            self.finish_step(result)

    def start(self):
        if self.running or not self.plan:
            return
        if any(s.action == "draft" for s in self.plan) and not llm_status(self.win.config.llm).configured:
            self.status.setText("Set up Local AI for draft steps.")
            return
        self.busy(True)
        self.index = 0
        self.advance()

    def advance(self):
        if not self.running:
            return
        if self.index >= len(self.plan):
            self.status.setText(f"Completed {len(self.plan)} steps.")
            self.plan = []
            self.busy(False)
            self.win._set_overlay("success", "Job complete", 2200)
            return
        step = self.plan[self.index]
        self.status.setText(f"Step {self.index + 1} of {len(self.plan)}")
        self.rows.setCurrentRow(self.index)
        self.win._set_overlay("working", f"{self.index + 1}/{len(self.plan)}    {step.label[:52]}")
        try:
            if step.action == "open":
                detail = self.win.system_actions.open_app(step.target).message
            elif step.action == "search":
                if not QDesktopServices.openUrl(QUrl(step.target)):
                    raise ValueError("Could not open your browser.")
                detail = "Opened in browser"
            elif step.action == "draft":
                self.call(LocalLlmClient(self.win.config.llm), step.value)
                return
            else:
                prefix = {
                    "note": "note: ",
                    "todo": "todo: ",
                    "timer": "timer ",
                    "remind": "remind me to ",
                    "find": "find ",
                }[step.action]
                result = self.win.core.handle(prefix + step.value)
                if not result.ok or result.requires_confirmation:
                    raise ValueError(result.message)
                if step.action == "timer":
                    self.win.desktop.start("Timer", result.payload["seconds"])
                self.win.notes_panel.refresh()
                self.win.todos_panel.refresh()
                self.win.reminders_panel.refresh()
                detail = result.message
                self.win._add_message("assistant", detail)
            self.finish_step(detail)
        except Exception as e:
            self.fail(str(e))

    def finish_step(self, detail):
        step = self.plan[self.index]
        self.rows.item(self.index).setText("✓   " + step.label + "\n     " + detail)
        self.win._log_event("task", step.label, detail[:400])
        self.index += 1
        self.next.start()

    def fail(self, message):
        self.cancel()
        self.status.setText(message)
        self.win._set_overlay("stopped", message[:170])

    def cancel(self):
        self.next.stop()
        self.job.cancel()
        if self.running:
            self.status.setText("Stopped. Completed steps are kept.")
            self.plan = []
            self.busy(False)
            if self.win.overlay:
                self.win.overlay.collapse()

    def reject(self):
        self.cancel()
        super().reject()

    def closeEvent(self, event):
        self.cancel()
        super().closeEvent(event)
