"""The app's two 3D components (decisions.md D44): three.js scenes served from app/static.

Streamlit loads the small script below, which imports the real module by URL; no build step.
"""

from pathlib import Path

import streamlit as st

STATIC = Path(__file__).resolve().parent / "static"
# Streamlit calls the default export again on every rerun, and its return value when the view goes
# away. The wait before disposing keeps one scene alive if a rerun does both.
GLUE = """
const views = new WeakMap();
export default function ({ data, parentElement: root, setStateValue }) {
  const fail = () => setStateValue("no3d", true);
  let view = views.get(root);
  if (view) clearTimeout(view.end);
  else {
    const url = new URL("app/static/%s", document.baseURI).href;
    view = { ready: import(url).then((m) => m.mount(root, data, fail)) };
    view.ready.catch((error) => { console.warn(error); fail(); });
    views.set(root, view);
  }
  view.ready.then((v) => v.update(data), () => {});
  return () => {
    view.end = setTimeout(() => {
      views.delete(root);
      view.ready.then((v) => v.dispose(), () => {});
    }, 400);
  };
}
"""
LIVE_HTML = """<div class="live"><div class="stage"><canvas role="img"></canvas>
<p class="wait">Loading the 3D model</p><div class="labels"></div></div>
<div class="tools" role="group" aria-label="View"></div>
<ol class="fall" aria-label="Temperatures from the chip to the outdoor air"></ol></div>"""
STORY_HTML = """<div class="story"><div class="stage"><canvas aria-hidden="true"></canvas>
<p class="wait">Loading the 3D model</p><div class="labels"></div>
<div class="rail" aria-hidden="true"></div></div><div class="steps"></div></div>"""


def _mount(name: str, html: str, data: dict) -> bool:
    """Show ``app/static/<name>.js`` with ``data``; returns whether 3D works in this browser."""
    component = st.components.v2.component(
        name, html=html, css=(STATIC / f"{name}.css").read_text(encoding="utf-8"),
        js=GLUE % f"{name}.js")
    result = component(data=data, key=name, default={"no3d": False}, on_no3d_change=lambda: None)
    return not result.no3d


def live_view(data: dict) -> bool:
    """The solved point on the 3D model; ``data`` is ``dcct.viz.scene.scene_data``."""
    return _mount("live_view", LIVE_HTML, data)


def story(values: dict) -> bool:
    """The scroll-driven tour; ``values`` is ``dcct.viz.scene.story_values``."""
    return _mount("story", STORY_HTML, values)
