/* @ds-bundle: {"namespace":"ReclaimUI","components":[{"name":"ContentBlock","sourcePath":"components/general/ContentBlock/ContentBlock.jsx"},{"name":"CtaButton","sourcePath":"components/general/CtaButton/CtaButton.jsx"},{"name":"Hero","sourcePath":"components/general/Hero/Hero.jsx"},{"name":"IntroCard","sourcePath":"components/general/IntroCard/IntroCard.jsx"},{"name":"Nav","sourcePath":"components/general/Nav/Nav.jsx"},{"name":"StatBadge","sourcePath":"components/general/StatBadge/StatBadge.jsx"}],"sourceHashes":{"components/general/ContentBlock/ContentBlock.jsx":"d18b5d739714","components/general/ContentBlock/ContentBlock.d.ts":"355c8ddaaf81","components/general/ContentBlock/ContentBlock.prompt.md":"46b644438e55","components/general/CtaButton/CtaButton.jsx":"08a7cf43b9d0","components/general/CtaButton/CtaButton.d.ts":"f883987e22f5","components/general/CtaButton/CtaButton.prompt.md":"79167af4e6a1","components/general/Hero/Hero.jsx":"d180d44fcdaf","components/general/Hero/Hero.d.ts":"e633b54ccc66","components/general/Hero/Hero.prompt.md":"2d15a17019f4","components/general/IntroCard/IntroCard.jsx":"57b825507b4f","components/general/IntroCard/IntroCard.d.ts":"49eb5ff5088e","components/general/IntroCard/IntroCard.prompt.md":"e24908962b52","components/general/Nav/Nav.jsx":"aa37732a7076","components/general/Nav/Nav.d.ts":"d7bbddb8e27f","components/general/Nav/Nav.prompt.md":"38fa88d41bb0","components/general/StatBadge/StatBadge.jsx":"cd787ec64931","components/general/StatBadge/StatBadge.d.ts":"67acb3af186f","components/general/StatBadge/StatBadge.prompt.md":"e4db54343d66"},"inlinedExternals":[],"builtBy":"cc-design-sync"} */
"use strict";
var ReclaimUI = (() => {
  var __create = Object.create;
  var __defProp = Object.defineProperty;
  var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
  var __getOwnPropNames = Object.getOwnPropertyNames;
  var __getProtoOf = Object.getPrototypeOf;
  var __hasOwnProp = Object.prototype.hasOwnProperty;
  var __esm = (fn, res, err) => function __init() {
    if (err) throw err[0];
    try {
      return fn && (res = (0, fn[__getOwnPropNames(fn)[0]])(fn = 0)), res;
    } catch (e) {
      throw err = [e], e;
    }
  };
  var __commonJS = (cb, mod) => function __require() {
    try {
      return mod || (0, cb[__getOwnPropNames(cb)[0]])((mod = { exports: {} }).exports, mod), mod.exports;
    } catch (e) {
      throw mod = 0, e;
    }
  };
  var __export = (target, all) => {
    for (var name in all)
      __defProp(target, name, { get: all[name], enumerable: true });
  };
  var __copyProps = (to, from, except, desc) => {
    if (from && typeof from === "object" || typeof from === "function") {
      for (let key of __getOwnPropNames(from))
        if (!__hasOwnProp.call(to, key) && key !== except)
          __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
    }
    return to;
  };
  var __toESM = (mod, isNodeMode, target) => (target = mod != null ? __create(__getProtoOf(mod)) : {}, __copyProps(
    // If the importer is in node compatibility mode or this is not an ESM
    // file that has been converted to a CommonJS file using a Babel-
    // compatible transform (i.e. "__esModule" has not been set), then set
    // "default" to the CommonJS "module.exports" for node compatibility.
    isNodeMode || !mod || !mod.__esModule ? __defProp(target, "default", { value: mod, enumerable: true }) : target,
    mod
  ));
  var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);

  // <define:import.meta.env>
  var init_define_import_meta_env = __esm({
    "<define:import.meta.env>"() {
    }
  });

  // shim:react-shim
  var require_react_shim = __commonJS({
    "shim:react-shim"(exports, module) {
      init_define_import_meta_env();
      var R = window.React;
      function np(p, k) {
        var o = {};
        for (var x in p) if (x !== "children") o[x] = p[x];
        if (k !== void 0) o.key = k;
        return o;
      }
      function jsx(t2, p, k) {
        var c = p && p.children;
        return c === void 0 ? R.createElement(t2, np(p, k)) : R.createElement(t2, np(p, k), c);
      }
      function jsxs(t2, p, k) {
        return R.createElement.apply(R, [t2, np(p, k)].concat(p.children));
      }
      module.exports = R;
      module.exports.jsx = jsx;
      module.exports.jsxs = jsxs;
      module.exports.jsxDEV = function(t2, p, k, s) {
        return (s ? jsxs : jsx)(t2, p, k);
      };
      module.exports.Fragment = R.Fragment;
    }
  });

  // dist/index.es.js
  var index_es_exports = {};
  __export(index_es_exports, {
    ContentBlock: () => qe,
    CtaButton: () => Ye,
    Hero: () => Be,
    IntroCard: () => _e,
    Nav: () => ke,
    StatBadge: () => De
  });
  init_define_import_meta_env();
  var import_jsx_runtime = __toESM(require_react_shim(), 1);
  var import_react = __toESM(require_react_shim(), 1);
  function Le(a, i = {}) {
    const n = (e) => a.querySelector(e), u = n(".rc-card-shadow"), f = n(".rc-card"), x = n(".rc-card-tilt"), y = n(".rc-card-front"), v = n(".rc-card-back"), I = a.querySelectorAll(".rc-rim"), ne = i.reducedMotion ?? window.matchMedia("(prefers-reduced-motion: reduce)").matches, ce = 560, L = 1150, l = 150, p = 600, C = l + p + 660, ie = L + C + 900 + 700, R = -9, j = 174, F = 3.1, O = 4.6, S = 14, G = 1 - Math.exp(-F), K = j - R, oe = K * (F * Math.exp(-F) / G) / (p / 1e3), _ = 180 - j, Z = Math.atan2((oe - O * _) / S, _), de = _ / Math.cos(Z), k = (e, r, s) => e < r ? r : e > s ? s : e, le = (e) => Math.sin(e * Math.PI / 2), he = (e) => 1 - Math.pow(1 - e, 3), me = (e) => e * e * (3 - 2 * e);
    function ue(e) {
      if (e <= 0) return 0;
      if (e < l) return R * le(e / l);
      if (e < l + p) {
        const s = (e - l) / p, c = (1 - Math.exp(-F * s)) / G;
        return R + K * c;
      }
      const r = (e - l - p) / 1e3;
      return 180 - de * Math.exp(-O * r) * Math.cos(S * r + Z);
    }
    function pe(e) {
      const r = (e - l - p) / 1e3;
      return r <= 0 ? 0 : Math.exp(-O * r) * Math.sin(S * r);
    }
    function fe(e) {
      const r = k(e / C, 0, 1), s = pe(e), c = e > 0 && e < l ? e / l : 0;
      return {
        rz: 9.5 * Math.sin(Math.PI * Math.pow(r, 0.82)) - s * 2.6,
        rx: -6.5 * Math.sin(Math.PI * Math.pow(r, 0.95)) + s * 1.7,
        ty: -22 * Math.sin(Math.PI * Math.pow(r, 0.88)) + c * 5,
        tx: 14 * Math.sin(Math.PI * r) + 4 * r
      };
    }
    function ve(e) {
      return {
        rx: 0.3 * Math.sin(e * 193e-5 + 1.7) + 0.19 * Math.sin(e * 471e-5 + 0.4) + 0.11 * Math.sin(e * 0.0111 + 2.9),
        ry: 0.34 * Math.sin(e * 171e-5 + 0.2) + 0.21 * Math.sin(e * 532e-5 + 2.2) + 0.09 * Math.sin(e * 0.0123 + 1.1),
        rz: 0.16 * Math.sin(e * 147e-5 + 3) + 0.1 * Math.sin(e * 61e-4 + 1.5),
        tx: 0.7 * Math.sin(e * 121e-5 + 1),
        ty: 0.6 * Math.sin(e * 164e-5 + 2.4)
      };
    }
    function V(e, r, s) {
      const c = Math.sqrt(e * e + r * r + s * s) || 1;
      return [e / c, r / c, s / c];
    }
    const B = V(0.4, -0.52, 0.75), Y = V(B[0], B[1], B[2] + 1), Me = 10, Ne = 3, xe = 1.8;
    function $(e, r, s) {
      const c = Math.max(0, r[0] * Y[0] + r[1] * Y[1] + r[2] * Y[2]), M = Math.abs(r[2]), h = Math.pow(c, Me), m = Math.pow(c, Ne), T = k(Math.pow(1 - M, xe) * 1.5, 0, 1), A = 50 - r[0] * 45, b = 50 + r[1] * 60, o = e.style;
      o.setProperty("--spec", h.toFixed(4)), o.setProperty("--aniso", (m * 0.6).toFixed(4)), o.setProperty("--fres", T.toFixed(4)), o.setProperty("--sx", A.toFixed(2) + "%"), o.setProperty("--sy", b.toFixed(2) + "%"), o.setProperty("--env-x", (50 + r[0] * 46).toFixed(2) + "%"), o.setProperty("--env-y", (50 - r[1] * 30).toFixed(2) + "%"), o.setProperty("--holo-x", ((r[0] * 0.5 + 0.5) * 260).toFixed(1) + "%"), o.setProperty("--aniso-deg", (-s * 0.8).toFixed(2) + "deg");
    }
    let J = 0;
    function ye() {
      const e = f.offsetWidth || 340, r = parseFloat(getComputedStyle(f).transformOrigin);
      J = (isNaN(r) ? e / 2 : r) - e / 2;
    }
    function Fe(e) {
      return -J * (1 - Math.cos(e * Math.PI / 180));
    }
    let D = 0, q = 0, H = 0, X = 0;
    function Q(e) {
      const r = a.getBoundingClientRect();
      D = ((e.clientX - r.left) / r.width - 0.5) * 16, q = ((e.clientY - r.top) / r.height - 0.5) * -16;
    }
    function ee() {
      D = 0, q = 0;
    }
    function z(e) {
      const r = k(e / ce, 0, 1), s = he(r);
      a.style.opacity = r < 1 ? me(r).toFixed(3) : "1", a.style.transform = "scale(" + (0.82 + 0.18 * s).toFixed(4) + ") translateY(" + ((1 - s) * 24).toFixed(2) + "px)";
      const c = e - L, M = ue(c), h = fe(c), m = ve(e);
      H += (D - H) * 0.09, X += (q - X) * 0.09;
      const T = -7 * Math.sin(e * 105e-5), A = H + m.ry, b = X + m.rx, o = Fe(M);
      x.style.transform = "translate3d(" + (m.tx + h.tx + o).toFixed(2) + "px," + (m.ty + h.ty + T).toFixed(2) + "px,0) rotateX(" + b.toFixed(3) + "deg) rotateY(" + A.toFixed(3) + "deg) rotateZ(" + m.rz.toFixed(3) + "deg)", f.style.transform = "rotateY(" + M.toFixed(3) + "deg) rotateX(" + h.rx.toFixed(3) + "deg) rotateZ(" + h.rz.toFixed(3) + "deg)";
      const re = (M + A) * Math.PI / 180, ae = (h.rx + b) * Math.PI / 180, se = h.rz + m.rz, Pe = Math.sin(re), w = Math.cos(re), ge = Math.sin(ae), U = Math.cos(ae), N = [Pe, -w * ge, w * U];
      $(y, N, se), $(v, [-N[0], -N[1], -N[2]], se);
      const Ae = 0.92 + 0.42 * Math.pow(1 - Math.abs(w * U), 2);
      I.forEach((be) => be.style.setProperty("--rim-b", Ae.toFixed(3)));
      const W = Math.abs(w * U), E = u.style;
      E.setProperty("--sh-x", (0.5 + 0.5 * W).toFixed(3)), E.setProperty("--sh-y", (0.86 + 0.24 * W).toFixed(3)), E.setProperty("--sh-o", (0.3 + 0.6 * W).toFixed(3)), E.setProperty(
        "--sh-tx",
        (-N[0] * 24 + (h.tx + o) * 0.6).toFixed(2) + "px"
      );
    }
    let P = null, g = null;
    function te(e) {
      P === null && (P = e);
      let r = e - P;
      i.loop && r >= ie && (P = e, r = 0), z(r), g = requestAnimationFrame(te);
    }
    return a.classList.add("rc-in"), ye(), ne ? (a.classList.add("rc-reduced"), z(L + C)) : (a.addEventListener("mousemove", Q), a.addEventListener("mouseleave", ee), z(0), g = requestAnimationFrame(te)), {
      destroy() {
        g && cancelAnimationFrame(g), a.removeEventListener("mousemove", Q), a.removeEventListener("mouseleave", ee);
      }
    };
  }
  function _e({
    wordmark: a = "RECLAIM",
    subtitle: i = "Amex Benefits Engine",
    value: n = "$2,984",
    status: u = "Reading history\u2026",
    backText: f = "Turn your spending history into every benefit you\u2019re owed.",
    loop: x = false,
    reducedMotion: y
  }) {
    const v = (0, import_react.useRef)(null);
    return (0, import_react.useEffect)(() => {
      if (!v.current) return;
      const I = Le(v.current, { loop: x, reducedMotion: y });
      return () => I.destroy();
    }, [x, y]), /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-root", ref: v, style: { opacity: 0 }, children: /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: "rc-card-scene", children: [
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-card-shadow", "aria-hidden": "true" }),
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-card-tilt", children: /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: "rc-card", children: [
        /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: "rc-card-face rc-card-front", children: [
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-metal-base", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-brush", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-env", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-holo", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-watermark", "aria-hidden": "true", children: n }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-grain", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-spec", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-aniso", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-fresnel", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-sweep rc-s1", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-sweep rc-s2", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: "rc-card-top", children: [
            /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-wordmark", children: a }),
            /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-wordmark-sub", children: i })
          ] }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: "rc-chip", "aria-hidden": "true", children: [
            /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", { className: "rc-chip-line l1" }),
            /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", { className: "rc-chip-line l2" }),
            /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", { className: "rc-chip-line l3" })
          ] }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-card-foot", children: "Member benefits \xB7 optimised" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: "rc-card-status", "aria-hidden": "true", children: [
            /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", { className: "rc-dot" }),
            u
          ] })
        ] }),
        /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("div", { className: "rc-card-face rc-card-back", children: [
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-metal-base", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-brush", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-env", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-holo", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-magstripe", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-grain", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-spec", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-aniso", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-fresnel", "aria-hidden": "true" }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("p", { className: "rc-one-liner", children: f }),
          /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", { className: "rc-one-liner-rule", "aria-hidden": "true" })
        ] }),
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-rim rc-rim-r", "aria-hidden": "true" }),
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-rim rc-rim-l", "aria-hidden": "true" }),
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-rim rc-rim-t", "aria-hidden": "true" }),
        /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-rim rc-rim-b", "aria-hidden": "true" })
      ] }) })
    ] }) });
  }
  function ke({
    brand: a = "RECLAIM",
    links: i = ["Benefits", "Activity", "Account"]
  }) {
    return /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("nav", { className: "rc-root rc-nav", children: [
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-nav-wordmark", children: a }),
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-nav-links", children: i.map((n) => /* @__PURE__ */ (0, import_jsx_runtime.jsx)("span", { children: n }, n)) })
    ] });
  }
  function Be({
    eyebrow: a = "Amex Benefits Engine",
    title: i = /* @__PURE__ */ (0, import_jsx_runtime.jsxs)(import_jsx_runtime.Fragment, { children: [
      "You\u2019ve earned it.",
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("br", {}),
      "Let\u2019s make sure you use it."
    ] }),
    body: n = "We read your Amex transaction history and surface exactly which benefits and statement credits you\u2019re leaving unclaimed \u2014 with the dollar figure, the reason, and the deadline.",
    actions: u
  }) {
    return /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("header", { className: "rc-root rc-hero", children: [
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-hero-eyebrow", children: a }),
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("h1", { children: i }),
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("p", { children: n }),
      u && /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-hero-actions", children: u })
    ] });
  }
  function Ye({
    children: a = "See My Benefits",
    variant: i = "solid",
    ...n
  }) {
    return /* @__PURE__ */ (0, import_jsx_runtime.jsx)(
      "button",
      {
        type: "button",
        className: "rc-cta" + (i === "ghost" ? " rc-cta-ghost" : ""),
        ...n,
        children: a
      }
    );
  }
  function De({
    value: a,
    label: i = "unclaimed, found in seconds"
  }) {
    return /* @__PURE__ */ (0, import_jsx_runtime.jsxs)("span", { className: "rc-root rc-stat", children: [
      /* @__PURE__ */ (0, import_jsx_runtime.jsx)("strong", { children: a }),
      " ",
      i
    ] });
  }
  function qe({ children: a = "Unclaimed credits" }) {
    return /* @__PURE__ */ (0, import_jsx_runtime.jsx)("div", { className: "rc-root rc-block", children: a });
  }
  return __toCommonJS(index_es_exports);
})();
window.ReclaimUI=ReclaimUI.__dsMainNs?Object.assign({},ReclaimUI,ReclaimUI.__dsMainNs,{__dsMainNs:undefined}):ReclaimUI;
