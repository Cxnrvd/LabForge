// Prints the FUXA project of the lab's page: two controllers over Modbus TCP and one screen. The page is
// the factory floor, or the wind farms when SUBSTATIONS names their two controllers.
"use strict";

const COIL = "000000";
const HOLDING = "400000";
// Temperatures travel as tenths of a degree.
const TENTHS = { mode: "linear", rawLow: 0, rawHigh: 10000, scaledLow: 0, scaledHigh: 1000 };

const FACTORY = [
  {
    host: process.env.BOILER_PLC || "plc-boiler",
    title: "Boiler",
    x: 40,
    rows: [
      ["Water temperature (°C)", "temperature", HOLDING, 1, "Int16", TENTHS],
      ["Wanted temperature (°C)", "setpoint", HOLDING, 1025, "Int16", TENTHS],
      ["Burner on", "burner", COIL, 1, "Bool"],
      ["Overheat alarm", "overheat", COIL, 2, "Bool"],
      ["Enabled", "enabled", COIL, 3, "Bool"],
    ],
    ask: { min: 20, max: 90 },
  },
  {
    host: process.env.CONVEYOR_PLC || "plc-conv",
    title: "Conveyor",
    x: 520,
    rows: [
      ["Belt speed (rpm)", "speed", HOLDING, 1, "Int16"],
      ["Wanted speed (rpm)", "setpoint", HOLDING, 1025, "Int16"],
      ["Belt running", "running", COIL, 1, "Bool"],
      ["Overspeed alarm", "overspeed", COIL, 2, "Bool"],
      ["Enabled", "enabled", COIL, 3, "Bool"],
      ["Parts passed", "parts", HOLDING, 2, "Int16"],
    ],
    ask: { min: 0, max: 1500 },
  },
];

const substation = (host, title, x) => ({
  host,
  title,
  x,
  rows: [
    ["Voltage (kV)", "voltage", HOLDING, 1, "Int16", TENTHS],
    ["Current (A)", "current", HOLDING, 2, "Int16", TENTHS],
    ["Power to the grid (MW)", "feed", HOLDING, 3, "Int16", TENTHS],
    ["Breaker 1 closed", "breaker1", COIL, 1, "Bool"],
    ["Breaker 2 closed", "breaker2", COIL, 2, "Bool"],
    ["Connection to the grid lost", "lost", COIL, 5, "Bool"],
  ],
});

const names = (process.env.SUBSTATIONS || "").split(",").filter((n) => n && !n.includes("{"));
const TITLE = names.length === 2 ? "Wind farms" : "Factory floor";
const PLCS = names.length === 2
  ? [substation(names[0], "Wind farm north", 40), substation(names[1], "Wind farm south", 520)]
  : FACTORY;

const devices = {};
const items = {};
const svg = [];
const text = (x, y, size, colour, body, anchor = "start") =>
  `<text x="${x}" y="${y}" font-family="sans-serif" font-size="${size}" text-anchor="${anchor}" fill="${colour}" stroke-width="0">${body}</text>`;

const property = (tag, more) => ({
  events: [], variable: tag.name, variableId: tag.id, variableSrc: tag.device,
  alarmId: "", alarmSrc: "", alarm: "", alarmColor: "", ...more,
});

svg.push(text(40, 56, 28, "#1f2937", TITLE));
for (const plc of PLCS) {
  const tags = {};
  svg.push(`<rect x="${plc.x}" y="90" width="440" height="420" rx="8" fill="#f3f4f6" stroke="#9ca3af"/>`);
  svg.push(text(plc.x + 24, 130, 22, "#111827", plc.title));
  svg.push(text(plc.x + 416, 130, 14, "#6b7280", plc.host, "end"));
  plc.rows.forEach(([label, name, memaddress, address, type, scale], i) => {
    const tag = {
      id: `${plc.host}.${name}`, name, label: name, type, memaddress, address: String(address),
      divisor: "", options: null, daq: { enabled: false, interval: 60, changed: false }, format: null,
      ...(scale ? { scale } : {}),
    };
    tags[tag.id] = tag;
    const y = 180 + i * 38;
    const id = `VAL_${plc.host}-${name}`;
    svg.push(text(plc.x + 24, y, 17, "#374151", label));
    svg.push(`<g id="${id}" type="svg-ext-value">${text(plc.x + 416, y, 19, "#111827", "##.##", "end").replace("<text ", `<text id="T-${id}" `)}</g>`);
    items[id] = {
      id, type: "svg-ext-value", name: label, label: "Value",
      property: property({ ...tag, device: plc.host }, {
        ranges: [],
      }),
    };
  });
  if (plc.ask) {
    const setpoint = { ...tags[`${plc.host}.setpoint`], device: plc.host };
    const box = `HXI_${plc.host}-setpoint`;
    svg.push(text(plc.x + 24, 460, 17, "#374151", `Change it (${plc.ask.min} to ${plc.ask.max}, then Enter)`));
    svg.push(
      `<g id="${box}" type="svg-ext-html_input" fill="#ffffff" stroke="#6b7280">` +
      `<rect x="${plc.x + 326}" y="438" width="90" height="32" fill="#ffffff" stroke="#6b7280"/>` +
      `<foreignObject id="H-${box}" x="${plc.x + 326}" y="438" width="90" height="32">` +
      `<INPUT id="I-${box}" type="text" style="width: calc(100% - 7px); height: calc(100% - 7px); text-align: right; border: unset; background-color: #ffffff; color: #111827;"/>` +
      `</foreignObject></g>`,
    );
    items[box] = {
      id: box, type: "svg-ext-html_input", name: `${plc.title} setpoint`, label: "HtmlInput",
      property: property(setpoint, { options: { numeric: true, min: plc.ask.min, max: plc.ask.max, updated: true } }),
    };
  }
  devices[plc.host] = {
    id: plc.host, name: plc.host, type: "ModbusTCP", enabled: true, polling: 1000,
    property: { address: `${plc.host}:502`, port: null, slot: null, rack: null, slaveid: "1", timeout: 3000 },
    tags,
  };
}

console.log(JSON.stringify({
  version: "1.01",
  name: TITLE,
  server: { id: "0", name: "FUXA Server", type: "FuxaServer", property: {} },
  devices,
  hmi: {
    views: [{
      id: "v_factory", name: "MainView", type: "svg",
      profile: { width: 1000, height: 540, bkcolor: "#ffffffff", margin: 10 },
      items, variables: {},
      svgcontent: `<svg width="1000" height="540" xmlns="http://www.w3.org/2000/svg" xmlns:svg="http://www.w3.org/2000/svg" xmlns:html="http://www.w3.org/1999/xhtml"><g><title>Layer 1</title>${svg.join("")}</g></svg>`,
    }],
    layout: { start: "v_factory", showdev: true, navigation: { mode: "void", type: "inline", items: [] }, header: {} },
  },
}));
