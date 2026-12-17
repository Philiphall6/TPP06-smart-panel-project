/* ES5 wrapper so an old engine can report missing modern syntax instead of
 * failing before the report. These are prerequisites, not HA certification. */
var tpp06NativeProbe = (function () {
  var results = [];
  function check(name, group, fn) {
    try {
      results.push({name: name, group: group, ok: !!fn()});
    } catch (e) {
      results.push({name: name, group: group, ok: false,
        error: String(e).substring(0, 180)});
    }
  }
  function syntax(name, source) {
    check(name, "javascript", function () { return (new Function(source))(); });
  }
  check("json", "javascript", function () {
    return JSON.parse(JSON.stringify({value: 42})).value === 42;
  });
  check("date_clock", "javascript", function () {
    return Date.now() > 1700000000000 && Date.now() < 4102444800000;
  });
  syntax("classes", "class Test { value() { return 42; } } return new Test().value() === 42;");
  syntax("arrow_functions", "return ((a) => a + 1)(41) === 42;");
  syntax("optional_chaining", "return ({a:{b:42}})?.a?.b === 42;");
  syntax("nullish_coalescing", "return (null ?? 42) === 42;");
  syntax("bigint", "return 9007199254740993n + 1n === 9007199254740994n;");
  syntax("async_syntax", "return typeof (async function () { await 1; }) === 'function';");
  check("promise", "javascript", function () {
    return typeof Promise === "function" && Promise.resolve(42) instanceof Promise;
  });
  check("map", "javascript", function () {
    return new Map([["value", 42]]).get("value") === 42;
  });
  check("set", "javascript", function () {
    return new Set([1, 1, 2]).size === 2;
  });
  check("custom_elements", "browser", function () {
    return typeof customElements !== "undefined" && typeof customElements.define === "function";
  });
  check("shadow_dom", "browser", function () {
    return typeof document !== "undefined" &&
      typeof document.createElement("div").attachShadow === "function";
  });
  check("fetch", "browser", function () { return typeof fetch === "function"; });
  check("websocket_symbol_only", "browser_presence", function () { return typeof WebSocket === "function"; });
  check("mutation_observer_registration", "browser", function () {
    var observer = new MutationObserver(function () {});
    observer.observe(document.createElement("div"), {childList: true});
    observer.disconnect();
    return true;
  });
  check("local_storage", "browser", function () {
    if (typeof localStorage === "undefined") return false;
    var key = "tpp06-native-capability-probe";
    localStorage.setItem(key, "42");
    var ok = localStorage.getItem(key) === "42";
    localStorage.removeItem(key);
    return ok;
  });
  check("animation_frame_symbol_only", "browser_presence", function () {
    return typeof requestAnimationFrame === "function";
  });
  return {schema: 1, purpose: "HA native prerequisites; not an HA compatibility test", results: results};
}());
