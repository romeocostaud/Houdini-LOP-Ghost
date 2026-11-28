# Ghost

See other LOP nodes in the Solaris viewport without wiring them in.

> **DISCLAIMER:** Claude ENTIRELY wrote this. I'm not taking credit for it at all, I just had the idea, gave instructions, and mainly complained. I wanted a proper solution to the itch, and vibe coding gave me the scratch. Solaris has no ghosting (no template flag, SideFX says so), so for years I merged stuff in, worked, and unplugged it again. I got bored of that, so this is my approach: I asked for a ghost I can toggle without wiring anything, then a chooser to find nodes by name or color because I have tons of LOP nodes, then Proxy and Bounding Box display per ghost, Clay and Textured looks, an opacity slider, and a button to remove everything. Several times I said "no, not like that". Then it worked.
>
> Fork it, mod it, reuse it, I don't mind. Found a bug? Tell me, or better, break it on purpose and prove you're smarter than the AI.

Solaris has no ghosting like SOPs do. When a node only gets part of the scene
as input (a layout node fed with asset references, an edit branch...), you
merge the rest to get some context, do your work, then unplug the merge.
Ghost shows any other node in the viewport while you work, without that merge.

<video src="https://github.com/romeocostaud/Houdini-LOP-Ghost/raw/main/docs/ghostDemo.mp4" controls muted loop width="100%"></video>

*A 30 s walkthrough. [Open the video full size](docs/ghostDemo.mp4).*

[![Ghost demo preview](docs/ghostDemo.gif)](docs/ghostDemo.mp4)

| The viewed node on its own | Same node, with a ghost of the canyon walls |
|---|---|
| ![before](docs/01_viewedNodeOnly.jpg) | ![ghost](docs/02_ghostCanyonWalls.jpg) |

Nothing is added to your scene. No node is created or connected, and a ghost
is never part of a node output, a USD export or a render. Ghosts only show in
the regular viewport: switch the viewport to Karma or another render delegate
and they are hidden until you switch back.

## Install

1. Download this repository (Code > Download ZIP) and unzip it.
2. Copy the `ghost` folder and `ghost.json` into your Houdini packages folder,
   for example `Documents/houdini22.0/packages/`
3. Restart Houdini.
4. Add the shelf once: click the `+` at the right of the shelf tabs, then
   **Shelves > Ghost**.

The panel is also in **New Pane Tab Type > Ghost**.
To uninstall, delete `ghost` and `ghost.json`.

## Use

Select one or more LOP nodes, connected or not, and click **Ghost Selected**.
They show up in a see-through clay look. They can't be selected, their lights
don't light the viewport, and they update on their own when you edit them.

### Display

Each row has a Display menu. A row applies to everything under it: set it on
the ghost for the whole node, or open the tree and set it on a group or a
single asset. With several rows selected, the menu changes all of them.

- **Proxy**: default, uses the proxy geometry when the asset has one.
- **Render**: full geometry. Over 5M polygons, you are asked first.
- **Bounding Box**: cheapest way to keep big pieces around.
- **Hidden**

![bounds](docs/03_boundingBox.jpg)

Selecting a row highlights it in the viewport, without touching your Houdini
selection. The bottom line shows how many polygons the selection weighs in
Render.

![highlight](docs/04_selectionHighlight.jpg)

The cross at the end of a row removes it: the whole ghost on the first row, or
just that part on the rows below. Right-click the ghost > Restore Removed
Parts brings them back.

### Material

**Clay** is the neutral see-through look, driven by the Opacity slider.
**Textured** shows the original materials. It applies to all ghosts.

![textured](docs/05_textured.jpg)

### Choosing nodes in a big network

The second button (Choose Nodes to Ghost) lists the nodes of the network.
Type in Find to filter by name, or click a color to keep only the nodes with
that color. Shift-click adds a color, Ctrl-click removes one. Giving a color
to your "output" nodes is the quickest way to get straight to the ones worth
ghosting.

![chooser](docs/06_chooseNodesByColor.jpg)

### Other controls

- **Checkbox** on a ghost: show or hide it.
- **Hide what the viewed node already shows**: when a ghost contains the node
  you are working on, its copy of your assets is hidden so you don't see them
  twice.
- **Refresh All Ghosts**, **Remove All Ghosts**: the two buttons on the right.
- Right-click a ghost: Auto Refresh, Refresh, Select Node, Restore Removed
  Parts, Remove Ghost.

### Cameras in the viewport camera list

Solaris only lists the cameras of the node you are looking at. Houdini can pin
a camera so it stays in the viewport camera menu whatever node you view, and
Ghost gives that a small window.

1. Select one or more LOP nodes (a Camera LOP, or any node whose output holds
   cameras, even from a USD layer).
2. Click **Pin Cameras** on the Ghost shelf, or the camera button at the end of
   the panel header, after Remove All Ghosts.
3. The top list shows the cameras found in the selected nodes. Pick some and
   click **Always Show in Camera List**.
4. They now appear in the viewport camera menu (USD: /path/to/camera), without
   wiring or merging anything.

The bottom list holds what is pinned. To drop a camera, select it there and
click **Remove from Camera List**.

The list is remembered per scene file, in `ghostCameras.json` in your Houdini
preferences folder, and pinned again when you open the scene. A camera whose
node was deleted or renamed stays in the list until you remove it.

## Good to know

- A ghost is a snapshot of the node output, refreshed shortly after the node
  changes. Ghosting a node downstream of the one you view means it recooks
  after your edits: turn off Auto Refresh on it if it is heavy.
- Ghosts are cleared when you open or reset a scene, and are never saved in
  the .hip.
- Ghosts are drawn through the viewport overrides of the LOP network, under
  `/__ghost`.

The startup file that pins your cameras again lives in `ghost/python3.13libs`,
the Python folder of Houdini 22. For another Houdini version, rename it to match
(for example `python3.11libs`).

Tested on Houdini 22.0.400 only.
