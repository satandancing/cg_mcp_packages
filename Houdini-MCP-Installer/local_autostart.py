"""Local policy: keep MCP available after creating/loading a HIP."""
import os
import hou

def _restart():
    if os.environ.get('FXHOUDINIMCP_AUTOSTART', '1') == '1':
        try:
            from fxhoudinimcp_server import startup
            startup.ensure_running(wait=False)
        except Exception as exc:
            print('[fxhoudinimcp] File-event auto-start failed:', exc)

def _file_event(event_type):
    if event_type in (hou.hipFileEventType.AfterClear, hou.hipFileEventType.AfterLoad):
        import hdefereval
        hdefereval.executeDeferred(_restart)

def install():
    # Re-sourcing uiready.py must not accumulate callbacks.
    for callback in hou.hipFile.eventCallbacks():
        if getattr(callback, '__module__', '') == __name__:
            hou.hipFile.removeEventCallback(callback)
    hou.hipFile.addEventCallback(_file_event)
    _restart()
