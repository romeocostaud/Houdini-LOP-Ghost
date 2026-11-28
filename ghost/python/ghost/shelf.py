# DISCLAIMER: Claude ENTIRELY wrote this. I'm not taking credit for it at all,
# I just had the idea, gave instructions, and mainly complained. I wanted a
# proper solution to the itch, and vibe coding gave me the scratch. Solaris
# has no ghosting (no template flag, SideFX says so), so for years I merged
# stuff in, worked, and unplugged it again. I got bored of that, so this is my
# approach: I asked for a ghost I can toggle without wiring anything, then a
# chooser to find nodes by name or color because I have tons of LOP nodes,
# then Proxy and Bounding Box display per ghost, Clay and Textured looks, an
# opacity slider, and a button to remove everything. Several times I said "no,
# not like that". Then it worked.
#
# Fork it, mod it, reuse it, I don't mind. Found a bug? Tell me, or better,
# break it on purpose and prove you're smarter than the AI.

import hou
from ghost import core


def open_panel():
    iface = hou.pypanel.interfaceByName("ghost")
    if iface is None:
        hou.ui.displayMessage("The Ghost panel is not installed (python_panels/ghost.pypanel).",
                              severity=hou.severityType.Error, title="Ghost")
        return
    for tab in hou.ui.paneTabs():
        if tab.type() == hou.paneTabType.PythonPanel and tab.activeInterface() == iface:
            tab.setIsCurrentTab()
            return
    tab = hou.ui.curDesktop().createFloatingPaneTab(
        hou.paneTabType.PythonPanel,
        size=(hou.ui.scaledSize(380), hou.ui.scaledSize(560)))
    tab.setActiveInterface(iface)
    try:
        tab.showToolbar(False)
        tab.floatingPanel().setName("Ghost")
    except Exception:
        pass


def ghost_selected():
    core.ghost_selected()


def clear():
    core.clear_all()
    hou.ui.setStatusMessage("Ghost: all ghosts removed.")


def pin_cameras():
    from ghost import cameras
    cameras.open_dialog()
