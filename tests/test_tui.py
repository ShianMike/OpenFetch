import asyncio

from textual.widgets import Static

from openfetch.app.tui import OpenFetchTUI, QuickActionItem, VariableItem
from openfetch.core.registry import initialize_registry, registry


class DummySelectedEvent:
    def __init__(self, item):
        self.item = item


class DummyButtonEvent:
    def __init__(self, button):
        self.button = button


def run_async(coro):
    return asyncio.run(coro)


def test_hrrr_products_render_as_readable_workspace_rows():
    async def scenario():
        initialize_registry()
        app = OpenFetchTUI()

        async with app.run_test(size=(150, 44)) as pilot:
            assert app.query_one("#model-picker").display is True
            assert app.query_one("#model-workspace").display is False

            app.active_connector = registry.get("hrrr")
            await pilot.pause()

            assert app.query_one("#model-picker").display is False
            assert app.query_one("#model-workspace").display is True
            assert app.query_one("#workspace-body").region.height >= 10
            assert app.query_one("#variables-list").region.height >= 4

            variables = app.filtered_variable_options
            assert len(variables) == 53
            assert variables[0]["value"] == "upper_300_hgt_wind"
            assert variables[0]["label"] == "300 mb Height, Wind"
            assert variables[-1]["value"] == "freezing_rain_qpf"
            assert variables[-1]["label"] == "Total Freezing Rain QPF"

            region_buttons = [
                button
                for button in app.query(".option-btn")
                if getattr(button, "param_key", None) == "region"
            ]
            assert [button.option_value for button in region_buttons[:2]] == [
                "native",
                "conus",
            ]

            help_text = str(app.query_one("#variables-help", Static).renderable)
            assert "53 available" in help_text
            assert "Surface-Based CAPE" in help_text

    run_async(scenario())


def test_product_filter_and_multi_selection_updates_preview():
    async def scenario():
        initialize_registry()
        app = OpenFetchTUI()

        async with app.run_test(size=(150, 44)) as pilot:
            app.active_connector = registry.get("gfs")
            await pilot.pause()

            app.variable_query = "qpf"
            await app.build_variable_options(app.active_connector)
            variables = app.filtered_variable_options

            assert variables
            assert all(
                "qpf" in str(option["value"]).lower()
                or "qpf" in option.get("label", "").lower()
                or "qpf" in option.get("description", "").lower()
                or "qpf" in option.get("group", "").lower()
                for option in variables
            )

            total_qpf_option = next(
                option for option in variables if option["value"] == "qpf_total"
            )
            total_qpf = VariableItem("variable", total_qpf_option)
            app.on_list_view_selected(DummySelectedEvent(total_qpf))

            assert app.resolved_params["variable"] == ["sfc_tmp_2m", "qpf_total"]
            help_text = str(app.query_one("#variables-help", Static).renderable)
            assert "Selected 2 variable products" in help_text
            assert "openfetch fetch gfs sfc_tmp_2m,qpf_total" in str(
                app.query_one("#clipboard-box", Static).renderable
            )

            philippines_button = next(
                button
                for button in app.query(".option-btn")
                if getattr(button, "param_key", None) == "region"
                and getattr(button, "option_value", None) == "philippines"
            )
            app.on_button_pressed(DummyButtonEvent(philippines_button))

            assert app.resolved_params["region"] == "philippines"
            assert "--region philippines" in str(
                app.query_one("#clipboard-box", Static).renderable
            )
            assert "Philippines" in str(
                app.query_one("#preview-body", Static).renderable
            )

            app.on_list_view_selected(DummySelectedEvent(total_qpf))
            assert app.resolved_params["variable"] == ["sfc_tmp_2m"]
            help_text = str(app.query_one("#variables-help", Static).renderable)
            assert "Selected variable: 2 m AGL Temperature" in help_text

    run_async(scenario())


def test_select_visible_and_clear_product_controls():
    async def scenario():
        initialize_registry()
        app = OpenFetchTUI()

        async with app.run_test(size=(150, 44)) as pilot:
            app.active_connector = registry.get("hrrr")
            await pilot.pause()

            app.variable_query = "qpf"
            await app.build_variable_options(app.active_connector)
            visible_values = [
                str(option["value"]) for option in app.filtered_variable_options
            ]
            assert visible_values

            app.action_select_visible_products()
            selected_values = app.resolved_params["variable"]
            assert "sbcape" in selected_values
            assert all(value in selected_values for value in visible_values)

            selected_box = str(
                app.query_one("#selected-products-box", Static).renderable
            )
            assert "Selected products" in selected_box

            app.action_clear_products()
            assert app.resolved_params["variable"] == []
            assert "Select at least one plot product" in str(
                app.query_one("#clipboard-box", Static).renderable
            )

    run_async(scenario())


def test_non_product_sources_render_quick_actions_not_missing_products():
    async def scenario():
        initialize_registry()
        app = OpenFetchTUI()
        aliases = ["spc", "nexrad", "goes", "metar", "usgs", "osm"]

        async with app.run_test(size=(150, 44)) as pilot:
            for alias in aliases:
                app.active_connector = registry.get(alias)
                await pilot.pause()

                title = str(app.query_one("#variables-title", Static).renderable)
                help_text = str(app.query_one("#variables-help", Static).renderable)
                body_text = str(app.query_one("#variables-list").render())
                quick_actions = list(app.query(QuickActionItem))

                assert title == "Quick Actions"
                assert "presets available" in help_text
                assert quick_actions
                assert "No selectable plot products are available" not in body_text

    run_async(scenario())


def test_quick_action_selection_updates_setup_and_preview():
    async def scenario():
        initialize_registry()
        app = OpenFetchTUI()

        async with app.run_test(size=(150, 44)) as pilot:
            app.active_connector = registry.get("usgs")
            await pilot.pause()

            nearby = next(
                item for item in app.query(QuickActionItem) if item.action_key == "nearby"
            )
            app.on_list_view_selected(DummySelectedEvent(nearby))

            assert app.resolved_params["minmagnitude"] == 1.0
            assert app.resolved_params["latitude"] == 37.7749
            assert app.resolved_params["longitude"] == -122.4194
            assert app.resolved_params["maxradiuskm"] == 500
            assert "Within 500.0 km" in str(
                app.query_one("#preview-body", Static).renderable
            )

    run_async(scenario())
