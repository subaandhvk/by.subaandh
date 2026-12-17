ReelKit.register("face_circle", {
  mount(el, beat) {
    el.querySelector('[data-slot="label"]').textContent = beat.props.label || "";
  },
  animate(tl, el, beat, kit) {
    const t = beat.start;
    // Circle reveal in: the face circle opens from its centre, the ring draws with it.
    tl.fromTo(kit.q(beat, ".circle"), { clipPath: "circle(0% at 50% 50%)" }, { clipPath: "circle(50% at 50% 50%)", duration: 0.5, ease: "power3.out" }, t);
    tl.fromTo(el.querySelector(".ring"), { scale: 0.2, opacity: 0 }, { scale: 1, opacity: 1, duration: 0.5, ease: "power3.out" }, t);
    if (beat.props.label) tl.fromTo(el.querySelector(".label"), { opacity: 0, y: 16 }, { opacity: 1, y: 0, duration: 0.4 }, beat.sync_time);
  },
});
