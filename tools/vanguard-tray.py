#!/usr/bin/env python3
"""Opt-in Vanguard status tray for darling-lol (StatusNotifierItem).

The tray shows, in the GNOME/AppIndicator area, whether the guest's Vanguard
is running: it polls /proc for a process carrying the Vanguard user daemon
(vgc/vgm/vgk), a Vanguard/mvg.framework path in argv[0], or the mvg.framework
mapping itself (the macOS framework runs dlopen'ed inside the client, so the
process keeps the client's name).  The shield icon switches between active and
idle, while the D-Bus Status stays "Active" so AppIndicator shells never hide
the item.  Clicking the icon opens a com.canonical.dbusmenu menu at
/StatusNotifierMenu with the live Vanguard status.  Read-only: it never
injects, never touches the client and writes nothing.

Enable with RCLOL_VANGUARD_TRAY=1; run-riot-client.sh then starts this script
detached.  It needs PyGObject (gi/Gio/GLib) and a session bus; without them it
exits with a short message instead of failing loudly.  Both D-Bus objects are
registered through Gio on purpose: dbus-python 1.4.0 cannot serialize the
dbusmenu GetLayout reply u(ia{sv}av) (a struct holding an array of variants),
while GLib.Variant serializes the whole layout without errors.
"""
import os
import sys
import tempfile

# Vanguard processes: exact comm/cmdline basenames of the user daemon and its
# helpers, plus path fragments of the framework the macOS daemon loads.
VANGUARD_EXACT = {"vgc", "vgm", "vgk", "vgc_daemon", "vgm_daemon", "vgk_daemon"}
VANGUARD_SUBSTR = ("vanguard", "mvg.framework", "mvg/")

POLL_SECONDS = 5

ITEM_PATH = "/StatusNotifierItem"
MENU_PATH = "/StatusNotifierMenu"

# The StatusNotifierItem node also carries the standard Properties interface:
# AppIndicator shells read Category/Id/Status/IconName/Menu through it.
INTROSPECTION = """<!DOCTYPE node PUBLIC "-//freedesktop//DTD D-BUS Object Introspection 1.0//EN"
"http://www.freedesktop.org/standards/dbus/1.0/introspect.dtd">
<node>
  <interface name="org.kde.StatusNotifierItem">
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="WindowId" type="u" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconThemePath" type="s" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <signal name="NewIcon"/>
    <signal name="NewToolTip"/>
  </interface>
  <interface name="org.freedesktop.DBus.Properties">
    <method name="Get">
      <arg type="s" name="interface_name" direction="in"/>
      <arg type="s" name="property_name" direction="in"/>
      <arg type="v" name="value" direction="out"/>
    </method>
    <method name="GetAll">
      <arg type="s" name="interface_name" direction="in"/>
      <arg type="a{sv}" name="properties" direction="out"/>
    </method>
    <signal name="PropertiesChanged">
      <arg type="s" name="interface_name"/>
      <arg type="a{sv}" name="changed_properties"/>
      <arg type="as" name="invalidated_properties"/>
    </signal>
  </interface>
  <interface name="org.freedesktop.DBus.Introspectable">
    <method name="Introspect">
      <arg type="s" name="xml_data" direction="out"/>
    </method>
  </interface>
</node>
"""

# The click menu: a com.canonical.dbusmenu object at /StatusNotifierMenu, the
# path the StatusNotifierItem's Menu property points at.  ubuntu-appindicators
# loads it through this exact interface (see its interfaces-xml/DBusMenu.xml).
MENU_INTROSPECTION = """<!DOCTYPE node PUBLIC "-//freedesktop//DTD D-BUS Object Introspection 1.0//EN"
"http://www.freedesktop.org/standards/dbus/1.0/introspect.dtd">
<node>
  <interface name="com.canonical.dbusmenu">
    <method name="GetLayout">
      <arg type="i" name="parentId" direction="in"/>
      <arg type="i" name="recursionDepth" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="u" name="revision" direction="out"/>
      <arg type="(ia{sv}av)" name="layout" direction="out"/>
    </method>
    <method name="GetGroupProperties">
      <arg type="ai" name="ids" direction="in"/>
      <arg type="as" name="propertyNames" direction="in"/>
      <arg type="a(ia{sv})" name="properties" direction="out"/>
    </method>
    <method name="GetProperty">
      <arg type="i" name="id" direction="in"/>
      <arg type="s" name="name" direction="in"/>
      <arg type="v" name="value" direction="out"/>
    </method>
    <method name="Event">
      <arg type="i" name="id" direction="in"/>
      <arg type="s" name="eventId" direction="in"/>
      <arg type="v" name="data" direction="in"/>
      <arg type="u" name="timestamp" direction="in"/>
    </method>
    <method name="AboutToShow">
      <arg type="i" name="id" direction="in"/>
      <arg type="b" name="needUpdate" direction="out"/>
    </method>
    <signal name="LayoutUpdated">
      <arg type="u" name="revision"/>
      <arg type="i" name="parent"/>
    </signal>
    <signal name="ItemsPropertiesUpdated">
      <arg type="a(ia{sv})" name="updatedProps"/>
      <arg type="a(ias)" name="removedProps"/>
    </signal>
  </interface>
  <interface name="org.freedesktop.DBus.Introspectable">
    <method name="Introspect">
      <arg type="s" name="xml_data" direction="out"/>
    </method>
  </interface>
</node>
"""


def find_vanguard(proot="/proc"):
    """Return the pids of running Vanguard processes (read-only /proc scan)."""
    found = []
    try:
        entries = os.listdir(proot)
    except OSError:
        return found
    for entry in entries:
        if not entry.isdigit():
            continue
        pid = int(entry)
        try:
            with open(os.path.join(proot, entry, "comm"), "rb") as handle:
                comm = handle.read().decode("utf-8", "replace").strip()
            with open(os.path.join(proot, entry, "cmdline"), "rb") as handle:
                cmdline = handle.read().replace(b"\0", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        if comm in VANGUARD_EXACT:
            found.append(pid)
            continue
        # Match on the executable (argv[0]) only: script arguments and the
        # tray's own command line must not trip the markers.
        tokens = cmdline.split()
        argv0 = tokens[0] if tokens else ""
        name = argv0.rsplit("/", 1)[-1]
        if name in VANGUARD_EXACT or any(marker in argv0 for marker in VANGUARD_SUBSTR):
            found.append(pid)
            continue
        # The macOS Vanguard framework also runs dlopen'ed inside the client:
        # the process keeps the client's name, but its mapping gives it away.
        try:
            with open(os.path.join(proot, entry, "maps"), "rb") as handle:
                maps = handle.read().decode("utf-8", "replace")
        except OSError:
            continue
        if "mvg.framework" in maps:
            found.append(pid)
    return found


RUNNING_ICON = "vanguard-running"
STOPPED_ICON = "vanguard-stopped"

_SHIELD_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24">
  <path d="M12 2L4 5.5v6.2c0 5.1 3.4 9.7 8 11.3 4.6-1.6 8-6.2 8-11.3V5.5L12 2z" fill="{fill}" stroke="#0f172a" stroke-width="1.2"/>
  {glyph}
</svg>
"""

_RUNNING_GLYPH = '<path d="M9 12.2l2 2 4.2-4.4" fill="none" stroke="#ffffff" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/>'
_STOPPED_GLYPH = '<circle cx="12" cy="12" r="2.6" fill="#ffffff"/>'


def ensure_icon_theme_dir(base_dir=None):
    """Write green (running) and red (stopped) shield SVGs and return their dir."""
    root = base_dir or os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    icon_dir = os.path.join(root, "darling-vanguard-icons")
    os.makedirs(icon_dir, exist_ok=True)
    specs = (
        (RUNNING_ICON, "#22c55e", _RUNNING_GLYPH),
        (STOPPED_ICON, "#ef4444", _STOPPED_GLYPH),
    )
    for name, fill, glyph in specs:
        path = os.path.join(icon_dir, f"{name}.svg")
        svg = _SHIELD_SVG.format(fill=fill, glyph=glyph)
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(svg)
        except OSError:
            pass
    return icon_dir


def tray_values(active, icon_theme_path=""):
    """Plain values for the StatusNotifierItem.

    Status is always "Active": AppIndicator shells (ubuntu-appindicators) hide
    Passive items entirely, which would defeat the point of the tray.  The
    active/idle state is carried by the red/green shield IconName and tooltip.
    """
    tooltip = (
        "Vanguard daemon running"
        if active
        else "Vanguard is not running (will start when the League client launches)"
    )
    return {
        "Category": "ApplicationStatus",
        "Id": "vanguard",
        "Title": "Vanguard (Darling)",
        "Status": "Active",
        "WindowId": 0,
        "IconName": RUNNING_ICON if active else STOPPED_ICON,
        "IconThemePath": icon_theme_path,
        "ToolTipTitle": "Vanguard",
        "ToolTipIcon": "",
        "ToolTipStatus": tooltip,
        # The item carries a com.canonical.dbusmenu object at /StatusNotifierMenu,
        # so a click opens that menu instead of activating the icon.
        "ItemIsMenu": True,
    }


def _filter(properties, property_names):
    """Properties filtered by name; an empty request keeps everything."""
    if not property_names:
        return dict(properties)
    return {key: value for key, value in properties.items() if key in property_names}


# Root menu item properties; the shell never shows the root's label.
ROOT_PROPERTIES = {"label": "Vanguard", "enabled": True, "visible": True}


def menu_items(active):
    """Plain dbusmenu items: (id, properties, children) triples.

    Item 1 is a disabled title row; item 2 is the live status, enabled so the
    shell renders it as a clickable info row.
    """
    status = (
        "Vanguard status: Running"
        if active
        else "Vanguard status: Not running (starts with League client)"
    )
    return [
        (1, {"label": "Vanguard (Darling)", "enabled": False, "visible": True,
             "type": "standard"}, []),
        (2, {"label": status, "enabled": True, "visible": True,
             "type": "standard"}, []),
    ]


def menu_layout(active, recursion_depth=-1, property_names=()):
    """Plain nested dbusmenu layout rooted at id 0: (id, properties, children).

    Mirrors com.canonical.dbusmenu GetLayout: recursion_depth -1 walks the
    whole tree and 0 returns only the root; property_names filters the
    property dicts (empty keeps everything).
    """
    def children(items, depth):
        if depth == 0:
            return []
        deeper = depth - 1 if depth > 0 else -1
        return [(item_id, _filter(props, property_names), children(kids, deeper))
                for item_id, props, kids in items]

    return (0, _filter(ROOT_PROPERTIES, property_names),
            children(menu_items(active), recursion_depth))


def _menu_property_variants(properties, property_names):
    """Plain property dicts as {name: GLib.Variant} for dbusmenu replies."""
    from gi.repository import GLib
    out = {}
    for key, value in _filter(properties, property_names).items():
        out[key] = GLib.Variant("b", bool(value)) if isinstance(value, bool) \
            else GLib.Variant("s", str(value))
    return out


def _menu_children_variants(children, depth, property_names):
    """Children of a menu node as GLib.Variant("(ia{sv}av)") items."""
    from gi.repository import GLib
    if depth == 0:
        return []
    deeper = depth - 1 if depth > 0 else -1
    return [GLib.Variant("(ia{sv}av)",
                         (child_id, _menu_property_variants(child_props, property_names),
                          _menu_children_variants(child_kids, deeper, property_names)))
            for child_id, child_props, child_kids in children]


def _menu_item_variant(node, depth, property_names):
    """One (ia{sv}av) dbusmenu node as a GLib.Variant, children included."""
    from gi.repository import GLib
    node_id, properties, children = node
    # The layout's children field is an array of variants, each holding an
    # (ia{sv}av) item (see the extension's DBusMenu.xml).  The struct slot
    # takes the raw list of child variants, not a pre-built "av" variant.
    return GLib.Variant("(ia{sv}av)",
                        (node_id, _menu_property_variants(properties, property_names),
                         _menu_children_variants(children, depth, property_names)))


def _menu_nodes(active):
    """Map of id -> (id, properties, children) for the live layout."""
    mapping = {}
    stack = [menu_layout(active)]
    while stack:
        node = stack.pop()
        mapping[node[0]] = node
        stack.extend(node[2])
    return mapping


def _item_variants(values):
    """StatusNotifierItem property values as {name: GLib.Variant}."""
    from gi.repository import GLib
    return {
        "Category": GLib.Variant("s", values["Category"]),
        "Id": GLib.Variant("s", values["Id"]),
        "Title": GLib.Variant("s", values["Title"]),
        "Status": GLib.Variant("s", values["Status"]),
        "WindowId": GLib.Variant("u", values["WindowId"]),
        "IconName": GLib.Variant("s", values["IconName"]),
        "IconThemePath": GLib.Variant("s", values["IconThemePath"]),
        # (sa(iiay)ss): title, icon (name + pixbufs), icon name, status text.
        "ToolTip": GLib.Variant("(sa(iiay)ss)", (values["ToolTipTitle"],
                                                 GLib.Variant("a(iiay)", []),
                                                 values["ToolTipIcon"],
                                                 values["ToolTipStatus"])),
        "Menu": GLib.Variant("o", MENU_PATH),
        "ItemIsMenu": GLib.Variant("b", values["ItemIsMenu"]),
    }


def main():
    try:
        from gi.repository import Gio, GLib
    except ImportError as error:
        print(f"vanguard-tray needs PyGObject (gi): {error}", file=sys.stderr)
        return 1

    try:
        conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    except GLib.Error as error:
        print(f"vanguard-tray needs a session bus: {error.message}", file=sys.stderr)
        return 1

    bus_name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
    icon_theme_path = ensure_icon_theme_dir()
    # Shared live state: the poll flips "active", the D-Bus callbacks read it.
    state = {"active": False, "revision": 1}

    def item_call(connection, sender, path, interface, method, parameters, invocation,
                  user_data=None):
        if interface != "org.freedesktop.DBus.Properties":
            invocation.return_error(Gio.dbus_error_quark(),
                                    Gio.DBusError.UNKNOWN_INTERFACE, interface)
            return
        values = _item_variants(tray_values(state["active"], icon_theme_path))
        if method == "Get":
            _, name = parameters.unpack()
            if name not in values:
                invocation.return_error(Gio.dbus_error_quark(),
                                        Gio.DBusError.UNKNOWN_PROPERTY, name)
                return
            invocation.return_value(GLib.Variant("(v)", (values[name],)))
        elif method == "GetAll":
            invocation.return_value(GLib.Variant("(a{sv})", (values,)))
        else:
            invocation.return_error(Gio.dbus_error_quark(),
                                    Gio.DBusError.UNKNOWN_METHOD, method)

    def menu_call(connection, sender, path, interface, method, parameters, invocation,
                  user_data=None):
        if interface != "com.canonical.dbusmenu":
            invocation.return_error(Gio.dbus_error_quark(),
                                    Gio.DBusError.UNKNOWN_INTERFACE, interface)
            return
        nodes = _menu_nodes(state["active"])
        if method == "GetLayout":
            parent_id, recursion_depth, property_names = parameters.unpack()
            node = nodes.get(int(parent_id), nodes[0])
            node_id, properties, children = node
            # Struct slots take raw tuples/lists, never pre-built variants.
            layout = (node_id, _menu_property_variants(properties, property_names),
                      _menu_children_variants(children, recursion_depth, property_names))
            invocation.return_value(GLib.Variant("(u(ia{sv}av))",
                                                 (state["revision"], layout)))
        elif method == "GetGroupProperties":
            ids, property_names = parameters.unpack()
            out = [(nodes[item_id][0], _menu_property_variants(nodes[item_id][1], property_names))
                   for item_id in ids if int(item_id) in nodes]
            invocation.return_value(GLib.Variant("(a(ia{sv}))", (out,)))
        elif method == "GetProperty":
            item_id, name = parameters.unpack()
            node = nodes.get(int(item_id))
            value = _filter(node[1] if node else {}, (name,)).get(name)
            if value is None:
                invocation.return_value(GLib.Variant("(v)", (GLib.Variant("s", ""),)))
            elif isinstance(value, bool):
                invocation.return_value(GLib.Variant("(v)", (GLib.Variant("b", value),)))
            else:
                invocation.return_value(GLib.Variant("(v)", (GLib.Variant("s", value),)))
        elif method == "Event":
            # Read-only tray: clicks and open/close events carry no action.
            invocation.return_value(GLib.Variant("()", ()))
        elif method == "AboutToShow":
            # Returning True prompts AppIndicator shells to refetch the menu
            # layout on click even if an earlier LayoutUpdated was coalesced.
            invocation.return_value(GLib.Variant("(b)", (True,)))
        else:
            invocation.return_error(Gio.dbus_error_quark(),
                                    Gio.DBusError.UNKNOWN_METHOD, method)

    # register_object wants the interface info, not the node info.
    item_iface = Gio.DBusNodeInfo.new_for_xml(INTROSPECTION).interfaces[0]
    menu_iface = Gio.DBusNodeInfo.new_for_xml(MENU_INTROSPECTION).interfaces[0]
    conn.register_object(ITEM_PATH, item_iface, item_call, None, None)
    conn.register_object(MENU_PATH, menu_iface, menu_call, None, None)
    Gio.bus_own_name_on_connection(conn, bus_name, Gio.BusNameOwnerFlags.NONE, None, None)

    # Register with the watcher when one is present; shells that enumerate
    # bus names still find the item without this.
    try:
        conn.call_sync("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher",
                       "org.kde.StatusNotifierWatcher", "RegisterStatusNotifierItem",
                       GLib.Variant("(s)", (bus_name,)), None, Gio.DBusCallFlags.NONE,
                       2000, None)
    except GLib.Error:
        pass

    def poll():
        active = bool(find_vanguard())
        if active == state["active"]:
            return True
        state["active"] = active
        values = _item_variants(tray_values(active, icon_theme_path))
        # Status stays Active in every state; only the icon and tooltip move.
        changed = {key: values[key] for key in ("IconName", "ToolTip")}
        conn.emit_signal(None, ITEM_PATH, "org.freedesktop.DBus.Properties",
                         "PropertiesChanged",
                         GLib.Variant("(sa{sv}as)",
                                      ("org.kde.StatusNotifierItem", changed,
                                       ["IconName", "ToolTip"])))
        conn.emit_signal(None, ITEM_PATH, "org.kde.StatusNotifierItem",
                         "NewIcon", None)
        conn.emit_signal(None, ITEM_PATH, "org.kde.StatusNotifierItem",
                         "NewToolTip", None)
        # The menu's status row follows the icon; tell the shell to refetch.
        state["revision"] += 1
        status_props = _menu_property_variants(menu_items(active)[1][1], ())
        conn.emit_signal(None, MENU_PATH, "com.canonical.dbusmenu",
                         "ItemsPropertiesUpdated",
                         GLib.Variant("(a(ia{sv})a(ias))",
                                      ([(2, status_props)], [])))
        conn.emit_signal(None, MENU_PATH, "com.canonical.dbusmenu",
                         "LayoutUpdated",
                         GLib.Variant("(ui)", (state["revision"], 0)))
        return True

    poll()
    GLib.timeout_add_seconds(POLL_SECONDS, poll)
    GLib.MainLoop().run()
    return 0


if __name__ == "__main__":
    sys.exit(main())