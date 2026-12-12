
const EnergyOneFieldUtils = (() => {
  const tokens = new WeakMap();
  async function getValue(doctype, name, field) {
    if (!name) return null;
    const doc = await velora.api('GET', '/api/resource/' + encodeURIComponent(doctype) + '/' + encodeURIComponent(name));
    return doc?.[field] ?? null;
  }
  async function fetchSet(frm, doctype, name, field, target, options = {}) {
    const state = tokens.get(frm) ?? {}; tokens.set(frm, state);
    const token = (state[target] ?? 0) + 1; state[target] = token;
    const source = frm.doc?.name;
    try {
      const value = await getValue(doctype, name, field);
      if (state[target] !== token || !frm.doc || frm.doc.name !== source) return null;
      if (options.overwrite || !frm.doc[target]) {
        if (frm.doc[target] !== value) frm.set_value(target, value);
      }
      return value;
    } catch (error) { if (state[target] === token) console.warn('EnergyOne related field fetch failed', error); return null; }
  }
  return {getValue, fetchSet};
})();

if (typeof module !== "undefined") module.exports = EnergyOneFieldUtils;
