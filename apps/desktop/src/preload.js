"use strict";
// The splash page can ask the app to try starting again. Nothing else is exposed.
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("labforge", {
  retry: () => ipcRenderer.invoke("labforge:retry"),
});
