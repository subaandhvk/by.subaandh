/**
 * Component registry: reel.json "type" → component folder (relative to this file).
 * These are the beats of the short-form style (styles/viral-short.json, the viral-short skill).
 *
 * Each folder holds:
 *   index.html   markup + <style> for one beat (data-slot / data-media hooks)
 *   animate.js   ReelKit.register(type, { mount, animate }) — runs in the browser
 *   schema.json  JSON-schema for beat.props + "x-reel" build rules
 *
 * To add a visual: create components/<type>/ with those three files and add one line here.
 */
export const components = {
  face_hook: "face_hook",
  text: "text",
  split: "split",
  checklist: "checklist",
  line_chart: "line_chart",
  cost: "cost",
  end_card: "end_card",
};

export default components;
