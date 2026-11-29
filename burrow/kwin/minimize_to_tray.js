// Loaded into KWin by Burrow while it runs (see burrow/minimize.py).
// On Wayland an app is not told when the compositor minimizes its window,
// so KWin tells Burrow instead, and Burrow hides the window into the tray.
const APP_ID = "io.github.narl3yyy_svg.Burrow";

function isBurrow(w) {
    return w && w.normalWindow && w.desktopFileName === APP_ID;
}

function watch(w) {
    if (!isBurrow(w)) return;
    w.minimizedChanged.connect(function () {
        if (w.minimized)
            callDBus(APP_ID, "/Burrow", APP_ID, "hideToTray");
    });
}

workspace.windowList().forEach(watch);
workspace.windowAdded.connect(watch);
