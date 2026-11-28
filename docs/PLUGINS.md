# NookFM Plugin Architecture (API v1.0)

## Installation Path

Place plugin directories in:

```text
~/.local/share/nookfm/plugins/<plugin-id>/
```

Each plugin directory must contain a `plugin.json` (or `manifest.json`) and a Python entry point.

## Security Model & Honest Limitations

**Important:** NookFM plugins are **in-process Python modules** and execute with the **exact same OS user permissions as NookFM itself**. They are **not sandboxed**. NookFM provides **error isolation** (exceptions during load, activation, metadata collection, or search are caught and logged without crashing the application), not OS-level sandboxing. Only install plugins from sources you trust.

## Manifest Schema (`plugin.json`)

```json
{
  "id": "word-count",
  "name": "Word & Line Counter",
  "version": "1.0.0",
  "description": "Adds line/word count metadata and context action.",
  "author": "Your Name",
  "min_api_version": "1.0",
  "entry_point": "plugin.py:WordCountPlugin",
  "capabilities": ["context_menu", "metadata_provider"],
  "dependencies": []
}
```

## Entry Point & `PluginContext`

Your plugin class implements `activate(ctx: PluginContext)` and optional `deactivate()`:

Available `PluginContext` methods:
- `ctx.register_context_action(ContextMenuAction(action_id, label, callback, targets="any"))` (`targets`: `"file"`, `"folder"`, `"empty"`, `"any"`)
- `ctx.register_toolbar_action(ToolbarAction(action_id, label, tooltip, callback))`
- `ctx.register_sidebar_page(SidebarPageSpec(page_id, title, widget_factory))`
- `ctx.register_settings_page(SettingsPageSpec(page_id, title, widget_factory))`
- `ctx.register_preview_handler(handler)` (`PreviewHandler` protocol)
- `ctx.register_conversion_engine(engine)` (`ConversionEngine` subclass)
- `ctx.register_metadata_provider(provider)` (`MetadataProvider` protocol)
- `ctx.register_search_provider(provider)` (`SearchProvider` protocol)
- `ctx.register_shortcut(key_sequence, description, callback)`
- `ctx.register_theme(name, theme_dict)`
- `ctx.get_setting(key, default)` / `ctx.set_setting(key, value)`
- `ctx.notify(message, level="info")`

See `examples/plugins/word_count_plugin/` for a complete working example.
