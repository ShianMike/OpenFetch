import asyncio
import os
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import (
    Footer,
    Input,
    Button,
    Static,
    Label,
    ListView,
    ListItem,
    TabbedContent,
    TabPane,
    DataTable,
    Log,
    ProgressBar,
)
from textual.reactive import reactive
from textual.binding import Binding

from openfetch.core.registry import registry, initialize_registry
from openfetch.cache.store import CacheStore
from openfetch.cli.main import copy_to_clipboard

# Initialize connectors
initialize_registry()


class ConnectorItem(ListItem):
    """List item wrapper for a connector."""

    def __init__(self, connector: Any):
        super().__init__(classes="connector-item")
        self.connector = connector

    def compose(self) -> ComposeResult:
        yield Label(self.connector.name, classes="connector-title")
        yield Label(self.connector.category, classes="connector-meta")
        yield Static(self.connector.description, classes="connector-description")


class VariableItem(ListItem):
    """Readable selector row for a weather plot product."""

    def __init__(self, param_key: str, option: Dict[str, Any], selected: bool = False):
        classes = "variable-item"
        if selected:
            classes += " variable-item-selected"
        super().__init__(classes=classes)
        self.param_key = param_key
        self.option = option
        self.option_value = str(option["value"])
        self.is_selected = selected

    def compose(self) -> ComposeResult:
        marker = "[x]" if self.is_selected else "[ ]"
        yield Label(
            f"{marker} {self.option.get('label', str(self.option['value']))}",
            classes="variable-code",
        )
        group = " / ".join(
            part
            for part in [self.option.get("category", ""), self.option.get("group", "")]
            if part
        )
        if group:
            yield Label(group, classes="variable-category")
        yield Static(
            self.option.get("description", self.option.get("label", "")),
            classes="variable-description",
        )


class QuickActionItem(ListItem):
    """Readable selector row for a connector quick action preset."""

    def __init__(self, action_key: str, action: Dict[str, Any]):
        super().__init__(classes="variable-item")
        self.action_key = action_key
        self.action = action
        self.params = action.get("params", {})

    def compose(self) -> ComposeResult:
        yield Label(
            self.action.get("label", self.action_key),
            classes="variable-code",
        )
        if self.params:
            param_text = ", ".join(
                f"{key}={value}" for key, value in self.params.items()
            )
            yield Static(param_text, classes="variable-description")


class OpenFetchTUI(App):
    """The main interactive Terminal UI for OpenFetch."""

    TITLE = "OpenFetch"
    SUB_TITLE = "Local-first dataset browser"

    CSS = """
    Screen {
        background: #0f1115;
        color: #d8d2c8;
    }

    #brand-bar {
        height: 5;
        padding: 1 2;
        background: #0b0d10;
        border-bottom: solid #2b2f36;
    }

    #brand-title {
        color: #f4eadc;
        text-style: bold;
        height: 1;
    }

    #brand-subtitle {
        color: #9f968a;
        height: 1;
    }

    #tui-tabs {
        background: #0f1115;
    }

    /* Column layout styling */
    #browser-layout {
        height: 1fr;
    }

    #model-picker {
        height: 1fr;
        padding: 1 2;
        background: #111419;
    }

    #model-picker-title {
        color: #f4eadc;
        text-style: bold;
        margin-bottom: 1;
    }

    #model-picker-subtitle {
        color: #9f968a;
        margin-bottom: 1;
    }

    #model-workspace {
        height: 1fr;
        background: #0f1115;
    }

    #workspace-header {
        height: 5;
        margin-top: 1;
        padding: 0 2;
        align: left middle;
        border-bottom: solid #2b2f36;
        background: #111419;
    }

    #back-to-models {
        width: 20;
        margin-right: 2;
    }

    #workspace-header-details {
        height: auto;
    }

    #workspace-title {
        color: #f4eadc;
        text-style: bold;
    }

    #workspace-desc {
        color: #9f968a;
        height: auto;
    }

    #workspace-body {
        height: 1fr;
        min-height: 10;
    }

    .form-panel {
        width: 54;
        padding: 1 2;
        background: #151820;
        border-right: solid #2b2f36;
    }

    .preview-panel {
        width: 1fr;
        background: #0f1115;
        padding: 1;
    }

    /* List styling */
    #connector-list {
        background: transparent;
        border: none;
        height: 1fr;
        margin-top: 1;
    }

    ListItem {
        padding: 1 1;
        background: transparent;
        color: #d8d2c8;
        height: auto;
        min-height: 5;
    }

    ListItem:hover {
        background: #20242c;
    }

    ListItem.-active {
        background: #d18b62;
        color: #0b0d10;
        text-style: bold;
    }

    .connector-title {
        color: #f4eadc;
        text-style: bold;
    }

    .connector-meta {
        color: #9f968a;
    }

    .connector-description {
        color: #817a71;
        height: auto;
    }

    /* Form styling */
    .form-title {
        text-style: bold;
        color: #f4eadc;
        margin-bottom: 1;
    }

    .form-field {
        margin-bottom: 1;
    }

    .field-label {
        color: #a9a096;
        margin-bottom: 0;
    }

    .field-input {
        background: #1b1f27;
        border: solid #2b2f36;
        color: #e6dfd2;
        height: 3;
    }

    .field-input:focus {
        border: tall #d18b62;
    }

    #form-fields-container {
        height: auto;
        margin-bottom: 1;
        padding-right: 1;
    }

    .param-key {
        color: #f4eadc;
        text-style: bold;
    }

    .param-help {
        color: #817a71;
        height: auto;
    }

    .param-example {
        color: #9f968a;
        height: auto;
        margin-bottom: 1;
    }

    .option-btn-selected {
        background: #d18b62;
        color: #0b0d10;
        text-style: bold;
    }

    .option-btn {
        width: 100%;
        margin-bottom: 1;
    }

    .option-summary {
        color: #c8c0b5;
        height: auto;
        margin-bottom: 1;
        padding: 0 1;
        background: #0b0d10;
        border: solid #2b2f36;
    }

    /* Button styles */
    Button {
        background: #1c1f26;
        color: #d8d2c8;
        border: solid #2c3240;
        height: 3;
        text-style: bold;
    }

    Button:hover {
        background: #282e3b;
        color: #f4eadc;
        border: solid #3d4659;
    }

    Button:focus {
        border: tall #d18b62;
        background: #20242c;
    }

    .variables-panel {
        width: 1fr;
        min-width: 44;
        padding: 1 2;
        background: #111419;
        border-right: solid #2b2f36;
    }

    #variables-title {
        color: #f4eadc;
        text-style: bold;
    }

    #variables-help {
        color: #9f968a;
        height: 2;
        margin-bottom: 1;
    }

    #variable-search-input {
        background: #1b1f27;
        border: solid #2b2f36;
        color: #e6dfd2;
        height: 3;
        margin-bottom: 1;
    }

    #variable-search-input:focus {
        border: tall #d18b62;
    }

    #product-controls {
        height: 3;
        margin-bottom: 1;
    }

    .product-control-btn {
        width: 1fr;
        margin-right: 1;
    }

    #selected-products-box {
        height: 3;
        margin-bottom: 1;
        padding: 0 1;
        background: #0b0d10;
        color: #c8c0b5;
        border: solid #2b2f36;
    }

    #variables-list {
        height: 1fr;
        min-height: 4;
        background: #0b0d10;
        border: solid #2b2f36;
    }

    .variable-item {
        height: auto;
        min-height: 4;
        padding: 1;
        background: transparent;
        color: #d8d2c8;
    }

    .variable-item:hover {
        background: #20242c;
    }

    .variable-item-selected {
        background: #d18b62;
        color: #0b0d10;
        text-style: bold;
    }

    .variable-code {
        color: #f4eadc;
        text-style: bold;
    }

    .variable-category {
        color: #d18b62;
    }

    .variable-description {
        color: #a9a096;
        height: auto;
    }

    #fetch-btn {
        background: #d18b62;
        color: #0b0d10;
        border: none;
        margin-top: 2;
        width: 100%;
    }

    #fetch-btn:hover {
        background: #e0a077;
    }

    #fetch-btn:focus {
        border: tall #f4eadc;
    }

    #cache-refresh-btn {
        background: #d18b62;
        color: #0b0d10;
        border: none;
    }

    #cache-refresh-btn:hover {
        background: #e0a077;
    }

    #cache-refresh-btn:focus {
        border: tall #f4eadc;
    }

    #cache-clear-btn {
        background: #a63e3e;
        color: #f4eadc;
        border: none;
    }

    #cache-clear-btn:hover {
        background: #bd4c4c;
    }

    #cache-clear-btn:focus {
        border: tall #f4eadc;
    }

    #cache-actions Button {
        margin-right: 2;
    }

    /* Preview Box styling */
    #preview-header {
        height: auto;
        border-bottom: solid #2b2f36;
        padding-bottom: 1;
        margin-bottom: 1;
    }

    #preview-title {
        text-style: bold;
        color: #f4eadc;
    }

    #preview-desc {
        width: 100%;
        height: auto;
    }

    #preview-scroll {
        background: #0b0d10;
        height: 1fr;
        border: solid #2b2f36;
    }

    #preview-body {
        color: #c8c0b5;
        padding: 1;
        height: auto;
    }

    #clipboard-box {
        min-height: 3;
        height: auto;
        margin-top: 1;
        padding: 0 1;
        background: #111419;
        color: #f4eadc;
        border: solid #343946;
        content-align: left middle;
    }

    /* Logs & Console styling */
    #console-pane {
        height: 8;
        border-top: solid #2b2f36;
        background: #0b0d10;
    }

    #console-log {
        background: transparent;
        color: #9db18f;
    }

    /* Tabs styling */
    TabbedContent {
        height: 1fr;
    }

    TabPane {
        padding: 0;
    }

    /* Help & Settings screen styling */
    .doc-text {
        padding: 2;
        color: #d8d2c8;
    }
    #cache-actions {
        margin-bottom: 1;
        height: 3;
    }
    #console-title {
        padding-left: 1;
    }
    #fetch-progress {
        display: none;
        margin-top: 1;
        margin-bottom: 1;
    }
    """

    BINDINGS = [
        Binding("/", "focus_search", "Search Sources", show=True),
        Binding("f", "trigger_fetch", "Fetch Dataset", show=True),
        Binding("c", "select_tab('cache')", "Cache Explorer", show=True),
        Binding("s", "select_tab('settings')", "Settings", show=True),
        Binding("h", "select_tab('help')", "Help", show=True),
        Binding("q", "quit", "Quit", show=True),
    ]

    active_connector = reactive(None)
    search_query = reactive("")
    resolved_params = reactive({})

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.cache_store = CacheStore()
        self.log_widget: Optional[Log] = None
        self.variable_query = ""
        self.filtered_variable_param_key: Optional[str] = None
        self.filtered_variable_options: List[Dict[str, Any]] = []

    def compose(self) -> ComposeResult:
        with Vertical(id="brand-bar"):
            yield Label("OpenFetch", id="brand-title")
            yield Label("local-first NOAA weather model terminal", id="brand-subtitle")

        with TabbedContent(id="tui-tabs"):
            with TabPane("Browser", id="browser-tab"):
                with Vertical(id="model-picker"):
                    yield Label("Choose a NOAA model", id="model-picker-title")
                    yield Static(
                        "Pick one model to open a dedicated fetch workspace.",
                        id="model-picker-subtitle",
                    )
                    yield Label("Search NOAA models", classes="field-label")
                    yield Input(
                        placeholder="e.g. hrrr, gfs, gefs...", id="search-input"
                    )
                    yield ListView(id="connector-list")

                with Vertical(id="model-workspace"):
                    with Horizontal(id="workspace-header"):
                        yield Button("Back to models", id="back-to-models")
                        with Vertical(id="workspace-header-details"):
                            yield Label("Model workspace", id="workspace-title")
                            yield Static("", id="workspace-desc")

                    with Horizontal(id="workspace-body"):
                        with VerticalScroll(classes="form-panel"):
                            yield Label("Model Setup", classes="form-title")
                            yield Vertical(id="form-fields-container")
                            yield ProgressBar(id="fetch-progress", show_eta=False)
                            yield Button("Fetch Dataset (f)", id="fetch-btn")

                        with Vertical(classes="variables-panel"):
                            yield Label("Plot Products", id="variables-title")
                            yield Static("", id="variables-help")
                            yield Input(
                                placeholder="Filter products, e.g. 500 mb, dew point, qpf...",
                                id="variable-search-input",
                            )
                            with Horizontal(id="product-controls"):
                                yield Button(
                                    "Select Visible",
                                    id="select-visible-products",
                                    classes="product-control-btn",
                                )
                                yield Button(
                                    "Clear",
                                    id="clear-products",
                                    classes="product-control-btn",
                                )
                            yield Static("", id="selected-products-box")
                            yield ListView(id="variables-list")

                        with Vertical(classes="preview-panel"):
                            with Vertical(id="preview-header"):
                                yield Label("Dataset Information", id="preview-title")
                                yield Label("", id="preview-desc")
                            yield Label("Equivalent CLI Command", classes="field-label")
                            yield Static("openfetch fetch ...", id="clipboard-box")
                            yield Label(
                                "Data Preview / File Info",
                                classes="field-label",
                                id="preview-data-lbl",
                            )
                            with VerticalScroll(id="preview-scroll"):
                                yield Static("", id="preview-body")

            with TabPane("Cache Explorer", id="cache-tab"):
                with Vertical(classes="doc-text"):
                    yield Label(
                        "[bold #d18b62]Local SQLite metadata cache[/bold #d18b62]",
                        id="cache-title",
                    )
                    with Horizontal(id="cache-actions"):
                        yield Button("Refresh Cache", id="cache-refresh-btn")
                        yield Button("Clear Cache", id="cache-clear-btn")
                    yield DataTable(id="cache-table")

            with TabPane("Settings", id="settings-tab"):
                with Vertical(classes="doc-text"):
                    yield Label(
                        "[bold #d18b62]Configuration and local system settings[/bold #d18b62]"
                    )
                    yield Static(id="settings-info")

            with TabPane("Help / Shortcuts", id="help-tab"):
                with Vertical(classes="doc-text"):
                    yield Label(
                        "[bold #d18b62]OpenFetch keyboard shortcuts and guide[/bold #d18b62]\n"
                    )
                    yield Static(
                        "OpenFetch is currently focused on NOAA weather model datasets.\n\n"
                        "[bold]Keyboard Shortcuts:[/bold]\n"
                        "  [bold #d18b62]/[/bold #d18b62]       - Jump cursor to the dataset search bar\n"
                        "  [bold #d18b62]f[/bold #d18b62]       - Trigger download/fetch for active dataset\n"
                        "  [bold #d18b62]c[/bold #d18b62]       - Switch to the cache explorer tab\n"
                        "  [bold #d18b62]s[/bold #d18b62]       - Switch to the settings panel\n"
                        "  [bold #d18b62]h[/bold #d18b62]       - Switch to this help page\n"
                        "  [bold #d18b62]q[/bold #d18b62]       - Quit OpenFetch\n"
                        "  [bold #d18b62]Tab[/bold #d18b62]     - Move focus to next input/field\n"
                        "  [bold #d18b62]Enter[/bold #d18b62]   - Select connector or submit field\n"
                        "  [bold #d18b62]Esc[/bold #d18b62]     - Go back / blur active input\n\n"
                        "[bold]Tips for custom values:[/bold]\n"
                        "  - Highlight any text field in the center panel and type your parameters.\n"
                        "  - Keep date and cycle set to latest unless you need an archived model run.\n"
                        "  - Select a model first, then choose a plot product in the workspace."
                    )

        # Console Logs at the very bottom
        with Vertical(id="console-pane"):
            yield Label(
                "System Operation Logs", classes="field-label", id="console-title"
            )
            yield Log(id="console-log")

        yield Footer()

    async def on_mount(self) -> None:
        """Populate lists and display default screen states on app start."""

        self.log_widget = self.query_one("#console-log", Log)
        self.log_message("System initiated. Loading connectors registry...")
        self.query_one("#model-workspace").display = False

        # Populate connectors list
        await self.update_connector_list()

        # Update settings view
        self.update_settings_tab()

        self.query_one("#search-input", Input).focus()

    def log_message(self, message: str):
        """Helper to print timestamped logs to bottom panel."""
        if self.log_widget:
            ts = datetime.now().strftime("%H:%M:%S")
            self.log_widget.write_line(f"[{ts}] {message}")

    async def update_connector_list(self) -> None:
        """Filter and update the list of displayed connectors based on search."""
        lst = self.query_one("#connector-list", ListView)
        await lst.clear()

        q = self.search_query.lower()
        matched = False
        for conn in registry.list_connectors():
            # Match by name, category, or alias
            if (
                q in conn.name.lower()
                or q in conn.category.lower()
                or any(q in a.lower() for a in conn.aliases)
            ):
                await lst.append(ConnectorItem(conn))
                matched = True

        if not matched:
            self.log_message(f"No connectors matched query: '{self.search_query}'")

    async def watch_search_query(self, value: str) -> None:
        """Reactive trigger when search input changes."""
        await self.update_connector_list()

    async def on_input_changed(self, event: Input.Changed) -> None:
        """Dynamically react to search bar updates or query parameter form changes."""
        if event.input.id == "search-input":
            self.search_query = event.value
        elif event.input.id == "variable-search-input":
            self.variable_query = event.value
            if self.active_connector:
                await self.build_variable_options(self.active_connector)
        elif event.input.has_class("param-input"):
            # Update the specific parameter in resolved_params reactive dictionary
            param_key = event.input.name
            val = event.value

            # Type cast based on parameter schema definitions
            if self.active_connector:
                schema = self.active_connector.parameters_schema.get(param_key, {})
                ptype = schema.get("type", "str")
                if ptype == "int":
                    try:
                        val = int(val) if val != "" else ""
                    except ValueError:
                        pass
                elif ptype == "float":
                    try:
                        val = float(val) if val != "" else ""
                    except ValueError:
                        pass

            # Trigger schema preview updates
            new_params = self.resolved_params.copy()
            new_params[param_key] = val
            self.resolved_params = new_params
            self.update_previews()

    async def watch_active_connector(self, connector: Any) -> None:
        """Triggered when user selects a different connector from the list."""
        if not connector:
            return

        self.log_message(f"Selected dataset: {connector.name}")
        self.query_one("#model-picker").display = False
        self.query_one("#model-workspace").display = True
        self.query_one("#workspace-title", Label).update(connector.name)
        self.query_one("#workspace-desc", Static).update(connector.description)

        # Populate initial parameters from connector's schema
        initial_params = {}
        for k, v in connector.parameters_schema.items():
            default_value = v.get("default", "")
            initial_params[k] = (
                [default_value]
                if self.is_product_option_field(k, v) and default_value != ""
                else default_value
            )
        self.resolved_params = initial_params

        # Re-render inputs in the center panel
        await self.build_form_fields(connector)

        # Re-render searchable variable list
        await self.build_variable_options(connector)

        # Re-populate labels and previews
        self.sync_option_buttons()
        self.update_previews()

    async def build_form_fields(self, connector: Any) -> None:
        """Dynamically render input textboxes for the active connector's schema."""
        container = self.query_one("#form-fields-container")
        # Remove old elements
        await container.remove_children()

        for key, schema in connector.parameters_schema.items():
            if schema.get("options"):
                if self.is_product_option_field(key, schema):
                    continue

                options = schema.get("options", [])
                selected_value = self.resolved_params.get(key, schema.get("default", ""))
                lbl = Label(key, classes="field-label param-key")
                hint = Static(schema.get("description", key), classes="param-help")
                container.mount(lbl)
                container.mount(hint)

                summary = Static(
                    self.format_single_option_summary(key, selected_value, options),
                    classes="option-summary",
                )
                summary.param_key = key
                summary.options = options
                container.mount(summary)

                for option in options:
                    button = Button(self.option_label(option), classes="option-btn")
                    button.param_key = key
                    button.option_value = self.option_value(option)
                    container.mount(button)
                continue

            default_val = str(schema.get("default", ""))
            lbl = Label(key, classes="field-label param-key")
            hint = Static(schema.get("description", key), classes="param-help")
            container.mount(lbl)
            container.mount(hint)

            example_bits = []
            if "example" in schema:
                example_bits.append(f"Example: {schema['example']}")
            if default_val != "":
                example_bits.append(f"Default: {default_val}")
            if example_bits:
                container.mount(
                    Static("  ".join(example_bits), classes="param-example")
                )

            inp = Input(
                value=default_val,
                placeholder=str(schema.get("example", f"Enter {key}...")),
                name=key,
                classes="param-input field-input",
            )
            container.mount(inp)

    async def build_variable_options(self, connector: Any) -> None:
        """Render the model variable catalog as readable selectable rows."""
        variable_list = self.query_one("#variables-list", ListView)
        search_input = self.query_one("#variable-search-input", Input)
        help_text = self.query_one("#variables-help", Static)
        await variable_list.clear()

        option_field = self.get_option_field(connector)
        if not option_field:
            self.filtered_variable_param_key = None
            self.filtered_variable_options = []
            search_input.display = False
            self.query_one("#variables-title", Label).update("Quick Actions")
            self.query_one("#select-visible-products", Button).display = False
            self.query_one("#clear-products", Button).display = False
            action_count = len(connector.quick_actions)
            help_text.update(
                f"{action_count} presets available. Pick one or edit setup fields."
                if action_count
                else "This source uses setup fields only."
            )
            self.query_one("#selected-products-box", Static).update(
                "Quick action presets"
            )
            if connector.quick_actions:
                for action_key, action in connector.quick_actions.items():
                    await variable_list.append(QuickActionItem(action_key, action))
                return

            await variable_list.append(
                ListItem(
                    Static(
                        "Edit the setup fields, then fetch this source.",
                        classes="variable-description",
                    )
                )
            )
            return

        self.query_one("#variables-title", Label).update("Plot Products")
        search_input.display = True
        self.query_one("#select-visible-products", Button).display = True
        self.query_one("#clear-products", Button).display = True
        param_key, _schema, options = option_field
        selected_values = self.get_selected_values(param_key)
        selected_lookup = {value.lower() for value in selected_values}
        query = self.variable_query.strip().lower()
        filtered_options = [
            option
            for option in options
            if not query
            or query in str(option["value"]).lower()
            or query in str(option.get("category", "")).lower()
            or query in str(option.get("group", "")).lower()
            or query in str(option.get("description", "")).lower()
            or query in str(option.get("label", "")).lower()
        ]
        self.filtered_variable_param_key = param_key
        self.filtered_variable_options = filtered_options

        help_text.update(
            self.format_option_summary(
                param_key, selected_values, options, len(filtered_options)
            )
        )
        self.update_selected_products_box(param_key, options)

        if not filtered_options:
            await variable_list.append(
                ListItem(
                    Static(
                        "No plot products match that filter.",
                        classes="variable-description",
                    )
                )
            )
            return

        for option in filtered_options:
            option_value = str(option["value"])
            selected = option_value.lower() in selected_lookup
            await variable_list.append(VariableItem(param_key, option, selected))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        """Handle fetch executions, or cache clears."""
        if event.button.id == "fetch-btn":
            self.action_trigger_fetch()
        elif event.button.id == "cache-refresh-btn":
            self.populate_cache_table()
        elif event.button.id == "cache-clear-btn":
            self.action_clear_cache()
        elif event.button.id == "back-to-models":
            self.action_back_to_models()
        elif event.button.id == "select-visible-products":
            self.action_select_visible_products()
        elif event.button.id == "clear-products":
            self.action_clear_products()
        elif event.button.has_class("option-btn"):
            param_key = getattr(event.button, "param_key", None)
            option_value = getattr(event.button, "option_value", None)
            if param_key and option_value is not None:
                new_params = self.resolved_params.copy()
                new_params[param_key] = option_value
                self.resolved_params = new_params
                self.sync_option_buttons()
                self.log_message(f"Set {param_key}: {option_value}")
                self.update_previews()

    def get_option_field(
        self, connector: Any
    ) -> Optional[Tuple[str, Dict[str, Any], List[Dict[str, Any]]]]:
        """Return the option field that should drive the product selector panel."""
        for key, schema in connector.parameters_schema.items():
            options = schema.get("options", [])
            if options and self.is_product_option_field(key, schema):
                return key, schema, options
        return None

    def is_product_option_field(self, key: str, schema: Dict[str, Any]) -> bool:
        """Return whether a schema option field represents plot products."""
        return schema.get("option_role") == "products" or key == "variable"

    def option_value(self, option: Any) -> str:
        """Extract a stable selectable value from a schema option."""
        if isinstance(option, dict):
            return str(option.get("value", option.get("label", "")))
        return str(option)

    def option_label(self, option: Any) -> str:
        """Extract a readable label from a schema option."""
        if isinstance(option, dict):
            return str(option.get("label", option.get("value", "")))
        return str(option)

    def format_single_option_summary(
        self, param_key: str, selected_value: Any, options: List[Any]
    ) -> str:
        """Build concise help for a single-select option picker."""
        selected = str(selected_value)
        label = selected
        for option in options:
            if self.option_value(option) == selected:
                label = self.option_label(option)
                break
        return f"Selected {param_key}: {label}."

    def coerce_selected_values(self, value: Any) -> List[str]:
        """Normalize selected product state to a unique list of ids."""
        if isinstance(value, (list, tuple, set)):
            raw_values = [str(item).strip() for item in value]
        else:
            raw_values = [part.strip() for part in str(value).split(",")]

        selected: List[str] = []
        for raw_value in raw_values:
            if raw_value and raw_value not in selected:
                selected.append(raw_value)
        return selected

    def get_selected_values(self, param_key: str) -> List[str]:
        """Return selected option ids for the active parameter field."""
        return self.coerce_selected_values(self.resolved_params.get(param_key, []))

    def set_selected_values(self, param_key: str, values: List[str]) -> None:
        """Write selected option ids and update dependent widgets."""
        new_params = self.resolved_params.copy()
        new_params[param_key] = self.coerce_selected_values(values)
        self.resolved_params = new_params
        self.sync_option_buttons()
        self.update_previews()

    def sync_form_inputs(self) -> None:
        """Mirror resolved parameter state into visible setup input fields."""
        for inp in self.query(Input).filter(".param-input"):
            param_key = inp.name
            if param_key in self.resolved_params:
                inp.value = str(self.resolved_params[param_key])

    def apply_quick_action(self, item: QuickActionItem) -> None:
        """Apply a connector quick-action preset to the setup form."""
        new_params = self.resolved_params.copy()
        for key, value in item.params.items():
            new_params[key] = value
        self.resolved_params = new_params
        self.sync_form_inputs()
        self.sync_option_buttons()
        self.update_previews()
        self.log_message(f"Applied quick action: {item.action.get('label', item.action_key)}")

    def action_select_visible_products(self) -> None:
        """Add every currently visible product row to the selected product list."""
        if not self.active_connector:
            return
        option_field = self.get_option_field(self.active_connector)
        if not option_field:
            return

        param_key, _schema, _options = option_field
        selected_values = self.get_selected_values(param_key)
        visible_options = (
            self.filtered_variable_options
            if self.filtered_variable_param_key == param_key
            else []
        )
        for option in visible_options:
            option_value = str(option["value"])
            if option_value not in selected_values:
                selected_values.append(option_value)
        self.set_selected_values(param_key, selected_values)
        self.log_message(f"Selected {len(visible_options)} visible plot products.")

    def action_clear_products(self) -> None:
        """Clear all selected plot products for the current model."""
        if not self.active_connector:
            return
        option_field = self.get_option_field(self.active_connector)
        if not option_field:
            return

        param_key, _schema, _options = option_field
        self.set_selected_values(param_key, [])
        self.log_message("Cleared selected plot products.")

    def selected_labels(
        self, selected_values: List[str], options: List[Dict[str, Any]]
    ) -> List[str]:
        """Map selected product ids to readable labels."""
        labels_by_value = {
            str(option["value"]).lower(): option.get("label", str(option["value"]))
            for option in options
        }
        return [labels_by_value.get(value.lower(), value) for value in selected_values]

    def update_selected_products_box(
        self, param_key: str, options: List[Dict[str, Any]]
    ) -> None:
        """Render a compact selected product summary."""
        selected_values = self.get_selected_values(param_key)
        selected_box = self.query_one("#selected-products-box", Static)
        if not selected_values:
            selected_box.update("Selected products: none")
            return

        labels = self.selected_labels(selected_values, options)
        shown_labels = labels[:3]
        suffix = (
            f" +{len(labels) - len(shown_labels)} more"
            if len(labels) > len(shown_labels)
            else ""
        )
        selected_box.update(
            f"Selected products ({len(labels)}): {', '.join(shown_labels)}{suffix}"
        )

    def sync_option_buttons(self) -> None:
        """Reflect current resolved params in segmented option button styles."""
        for button in self.query(Button).filter(".option-btn"):
            param_key = getattr(button, "param_key", None)
            option_value = getattr(button, "option_value", None)
            selected = param_key in self.resolved_params and str(
                self.resolved_params[param_key]
            ) == str(option_value)
            if selected:
                button.add_class("option-btn-selected")
            else:
                button.remove_class("option-btn-selected")
        for summary in self.query(Static).filter(".option-summary"):
            param_key = getattr(summary, "param_key", None)
            options = getattr(summary, "options", [])
            if param_key:
                selected_value = str(self.resolved_params.get(param_key, ""))
                summary.update(
                    self.format_single_option_summary(
                        param_key, selected_value, options
                    )
                )
        for item in self.query(VariableItem):
            param_key = getattr(item, "param_key", None)
            option_value = getattr(item, "option_value", None)
            selected_values = {
                value.lower() for value in self.get_selected_values(param_key or "")
            }
            selected = str(option_value).lower() in selected_values
            if selected:
                item.add_class("variable-item-selected")
            else:
                item.remove_class("variable-item-selected")
            item.is_selected = selected
            marker = "[x]" if selected else "[ ]"
            item.query_one(".variable-code", Label).update(
                f"{marker} {item.option.get('label', item.option_value)}"
            )
        if self.active_connector:
            option_field = self.get_option_field(self.active_connector)
            if option_field:
                param_key, _schema, options = option_field
                selected_values = self.get_selected_values(param_key)
                visible_count = (
                    len(self.filtered_variable_options)
                    if self.filtered_variable_param_key == param_key
                    else len(self.query(VariableItem))
                )
                self.query_one("#variables-help", Static).update(
                    self.format_option_summary(
                        param_key, selected_values, options, visible_count
                    )
                )
                self.update_selected_products_box(param_key, options)

    def format_option_summary(
        self,
        param_key: str,
        selected_value: Any,
        options: list[dict[str, Any]],
        visible_count: Optional[int] = None,
    ) -> str:
        """Build concise help for long option rows."""
        count_text = (
            f"{visible_count} shown"
            if visible_count is not None and visible_count != len(options)
            else f"{len(options)} available"
        )
        selected_values = self.coerce_selected_values(selected_value)
        if not selected_values:
            return f"No {param_key} selected. {count_text}."
        labels = self.selected_labels(selected_values, options)
        if len(labels) == 1:
            return f"Selected {param_key}: {labels[0]}. {count_text}."
        return f"Selected {len(labels)} {param_key} products. {count_text}."

    def update_previews(self) -> None:
        """Update live request text, clip commands, and connector details."""
        conn = self.active_connector
        if not conn:
            return

        desc = self.query_one("#preview-desc", Label)
        desc.update(
            f"[bold #d18b62]{conn.category}[/bold #d18b62] - {conn.description}"
        )

        option_field = self.get_option_field(conn)
        if option_field:
            param_key, _schema, _options = option_field
            if not self.get_selected_values(param_key):
                self.query_one("#clipboard-box", Static).update(
                    "Select at least one plot product."
                )
                self.query_one("#preview-body", Static).update(
                    "No plot products selected.\n\nSelect one or more products from the list before fetching."
                )
                return

        # Try resolving preview text and query command
        try:
            preview_text = conn.preview(self.resolved_params)

            # Simple CLI preview syntax
            cli_cmd = f"openfetch fetch {conn.aliases[0] if conn.aliases else conn.name.lower()}"
            if "variable" in self.resolved_params:
                selected_values = self.get_selected_values("variable")
                cli_cmd += f" {','.join(selected_values)}"
            elif "station" in self.resolved_params:
                cli_cmd += f" {self.resolved_params['station'].lower()}"

            # Append other variables to make it copyable
            for k, v in self.resolved_params.items():
                if (
                    k not in ["variable", "station"]
                    and v != ""
                    and v not in ["latest", "native", "global"]
                ):
                    flag_name = "fhr" if k == "forecast_hour" else k
                    cli_cmd += f" --{flag_name} {v}"

            self.query_one("#clipboard-box", Static).update(cli_cmd)
            self.query_one("#preview-body", Static).update(preview_text)
        except Exception as e:
            self.query_one("#preview-body", Static).update(
                f"[bold red]Validation Error:[/bold red]\n{str(e)}"
            )

    def action_trigger_fetch(self) -> None:
        """Async execution trigger to download and cache the dataset."""
        conn = self.active_connector
        if not conn:
            return

        self.log_message(f"Starting fetch for '{conn.name}'...")
        self.query_one("#fetch-btn", Button).disabled = True
        self.query_one("#fetch-btn", Button).label = "Downloading..."

        # Show progress bar
        progress_bar = self.query_one("#fetch-progress", ProgressBar)
        progress_bar.styles.display = "block"
        progress_bar.progress = 0

        def progress_cb(downloaded: int, total: int):
            if total > 0:
                progress_bar.update(total=total, progress=downloaded)
            else:
                progress_bar.update(progress=downloaded)

        async def run_fetch():
            try:
                # Capture params to avoid modification during fetch
                params = self.resolved_params.copy()
                result = await conn.fetch(
                    params, self.cache_store, progress_callback=progress_cb
                )

                if result.success:
                    self.log_message(
                        f"Fetch succeeded. Cached size: {result.size_bytes / 1024:.1f} KB"
                    )
                    # Update preview card
                    self.query_one("#preview-body", Static).update(
                        f"[bold green]{result.message}[/bold green]\n\n"
                        f"File saved: {result.file_path}\n"
                        f"Size: {result.size_bytes} bytes\n\n"
                        f"[bold]Data Preview:[/bold]\n{result.data_preview}"
                    )

                    # Copy equivalent CLI command to clipboard
                    if result.command_copied:
                        copy_to_clipboard(result.command_copied)
                        self.log_message(f"Clipboard sync: {result.command_copied}")
                else:
                    self.log_message(f"Fetch failed: {result.message}")
                    self.query_one("#preview-body", Static).update(
                        f"[bold red]Fetch Failed:[/bold red]\n{result.message}\n\n{result.data_preview or ''}"
                    )
            except Exception as e:
                self.log_message(f"Unhandled error during fetch: {str(e)}")
                self.query_one("#preview-body", Static).update(
                    f"[bold red]Unexpected Error:[/bold red]\n{str(e)}"
                )
            finally:
                self.query_one("#fetch-btn", Button).disabled = False
                self.query_one("#fetch-btn", Button).label = "Fetch Dataset (f)"
                progress_bar.styles.display = "none"  # hide progress bar
                self.populate_cache_table()  # Refresh cache database view tab
                self.update_settings_tab()  # Refresh system sizes

        # Launch background task
        asyncio.create_task(run_fetch())

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        """ListView callback when user highlights or clicks a connector list item."""
        if isinstance(event.item, ConnectorItem):
            self.active_connector = event.item.connector
        elif isinstance(event.item, VariableItem):
            selected_values = self.get_selected_values(event.item.param_key)
            selected_lookup = {value.lower() for value in selected_values}
            if event.item.option_value.lower() in selected_lookup:
                selected_values = [
                    value
                    for value in selected_values
                    if value.lower() != event.item.option_value.lower()
                ]
                action = "Removed"
            else:
                selected_values.append(event.item.option_value)
                action = "Added"
            self.set_selected_values(event.item.param_key, selected_values)
            self.log_message(
                f"{action} plot product: {event.item.option.get('label', event.item.option_value)}"
            )
        elif isinstance(event.item, QuickActionItem):
            self.apply_quick_action(event.item)

    def action_back_to_models(self) -> None:
        """Return from a model workspace to the NOAA model picker."""
        self.active_connector = None
        self.query_one("#model-workspace").display = False
        self.query_one("#model-picker").display = True
        self.query_one("#search-input", Input).focus()
        self.log_message("Returned to model picker.")

    def action_focus_search(self) -> None:
        """Search shortcut controller (/)."""
        if not self.query_one("#model-picker").display:
            self.action_back_to_models()
        self.query_one("#search-input", Input).focus()

    def action_select_tab(self, tab_id: str) -> None:
        """Switch current active navigation tab programmatically."""
        self.query_one("#tui-tabs", TabbedContent).active = f"{tab_id}-tab"
        if tab_id == "cache":
            self.populate_cache_table()

    def populate_cache_table(self) -> None:
        """Queries the cache store and populates the DataTable widget."""
        table = self.query_one("#cache-table", DataTable)
        table.clear(columns=True)

        table.add_columns(
            "ID", "Connector", "Cache Key", "Size (KB)", "Expires", "File Path"
        )
        items = self.cache_store.list_items()

        for idx, item in enumerate(items, 1):
            size_kb = f"{item['size_bytes'] / 1024:.1f}"
            expires = "Never"
            if item["expires_at"]:
                expires = datetime.fromtimestamp(item["expires_at"]).strftime(
                    "%Y-%m-%d %H:%M"
                )

            table.add_row(
                str(idx),
                item["connector"],
                item["query_key"],
                size_kb,
                expires,
                item["file_path"],
            )

        self.log_message("Cache table view refreshed.")

    def on_data_table_row_activated(self, event: DataTable.RowActivated) -> None:
        """Fired when user double-clicks or hits Enter on a row in the Cache DataTable."""
        row_key = event.row_key
        table = self.query_one("#cache-table", DataTable)
        row_data = table.get_row(row_key)
        file_path = row_data[5]

        if file_path and os.path.exists(file_path):
            self.log_message(f"Opening cached file natively: {file_path}")
            import subprocess

            try:
                if sys.platform.startswith("win"):
                    os.startfile(file_path)
                elif sys.platform == "darwin":
                    subprocess.run(["open", file_path])
                else:
                    subprocess.run(["xdg-open", file_path])
            except Exception as e:
                self.log_message(f"Failed to open file: {str(e)}")
        else:
            self.log_message(f"File not found on disk: {file_path}")

    def action_clear_cache(self) -> None:
        """Clears local database cache files and database records."""
        self.cache_store.clear()
        self.log_message("Metadata store and local files cleared.")
        self.populate_cache_table()
        self.update_settings_tab()

    def update_settings_tab(self) -> None:
        """Populates file path settings configurations."""
        info = self.query_one("#settings-info", Static)
        total_mb = self.cache_store.get_total_size() / (1024 * 1024)
        db_path = self.cache_store.db_path
        cache_dir = self.cache_store.cache_dir

        info.update(
            f" [bold #d18b62]Directories:[/bold #d18b62]\n"
            f"   - Database path:  [underline]{db_path}[/underline]\n"
            f"   - Cache directory: [underline]{cache_dir}[/underline]\n\n"
            f" [bold #d18b62]Storage metrics:[/bold #d18b62]\n"
            f"   - Active cache size: [bold #f4eadc]{total_mb:.2f} MB[/bold #f4eadc]\n"
            f"   - Total cached items: [bold #f4eadc]{len(self.cache_store.list_items())} datasets[/bold #f4eadc]\n\n"
            f" [bold #d18b62]Local API server:[/bold #d18b62]\n"
            f"   - Server entrypoint: `openfetch serve` (fastapi uvicorn daemon)\n"
            f"   - Host binding: `127.0.0.1:8000` (default)\n"
            f"   - API documentation endpoint: `http://127.0.0.1:8000/docs` (Swagger Interactive panel)"
        )


def run_tui():
    """TUI entry helper."""
    app = OpenFetchTUI()
    app.run()


if __name__ == "__main__":
    run_tui()
