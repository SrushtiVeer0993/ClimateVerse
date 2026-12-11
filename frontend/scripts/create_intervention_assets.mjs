import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import * as THREE from "three";
import { GLTFExporter } from "three/addons/exporters/GLTFExporter.js";

globalThis.FileReader = class FileReader {
  readAsArrayBuffer(blob) {
    blob.arrayBuffer().then((result) => {
      this.result = result;
      this.onloadend?.();
    });
  }
};

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const outputDirectory = resolve(root, "public", "assets", "interventions");
mkdirSync(outputDirectory, { recursive: true });

const materials = {
  solar: new THREE.MeshStandardMaterial({ color: "#147a9c", roughness: 0.32, metalness: 0.24 }),
  frame: new THREE.MeshStandardMaterial({ color: "#d1dddf", roughness: 0.38, metalness: 0.58 }),
  bracket: new THREE.MeshStandardMaterial({ color: "#566164", roughness: 0.52, metalness: 0.58 }),
  trunk: new THREE.MeshStandardMaterial({ color: "#76533b", roughness: 0.95 }),
  branch: new THREE.MeshStandardMaterial({ color: "#65472f", roughness: 0.96 }),
  canopy: new THREE.MeshStandardMaterial({ color: "#39785b", roughness: 0.88 }),
  canopyLight: new THREE.MeshStandardMaterial({ color: "#4f9068", roughness: 0.88 }),
  busBody: new THREE.MeshStandardMaterial({ color: "#dce7e6", roughness: 0.36, metalness: 0.15 }),
  busAccent: new THREE.MeshStandardMaterial({ color: "#35a6b8", roughness: 0.42, metalness: 0.18 }),
  window: new THREE.MeshStandardMaterial({ color: "#18343d", roughness: 0.2, metalness: 0.42 }),
  wheel: new THREE.MeshStandardMaterial({ color: "#2f3839", roughness: 0.82 }),
  headlight: new THREE.MeshStandardMaterial({ color: "#f8f2c7", roughness: 0.22 }),
  chargingBody: new THREE.MeshStandardMaterial({ color: "#edf3f1", roughness: 0.42, metalness: 0.12 }),
  chargingAccent: new THREE.MeshStandardMaterial({ color: "#22a96f", roughness: 0.38 }),
  screen: new THREE.MeshStandardMaterial({ color: "#69b6d0", roughness: 0.25, metalness: 0.28 }),
  cable: new THREE.MeshStandardMaterial({ color: "#303638", roughness: 0.8 }),
};

function mesh(geometry, material, name, position, rotation) {
  const item = new THREE.Mesh(geometry, material);
  item.name = name;
  if (position) item.position.set(...position);
  if (rotation) item.rotation.set(...rotation);
  item.castShadow = true;
  item.receiveShadow = true;
  return item;
}

function solarArray() {
  const group = new THREE.Group();
  group.name = "solar-array";
  const panelWidth = 0.052;
  const panelDepth = 0.032;
  for (let row = 0; row < 2; row++) {
    for (let column = 0; column < 2; column++) {
      const x = (column - 0.5) * panelWidth * 0.94;
      const z = (row - 0.5) * panelDepth * 0.94;
      const panel = new THREE.Group();
      panel.name = `panel-${row}-${column}`;
      panel.position.set(x, 0.006, z);
      panel.add(mesh(new THREE.BoxGeometry(panelWidth, 0.004, panelDepth), materials.solar, "photovoltaic"));
      panel.add(mesh(new THREE.BoxGeometry(panelWidth + 0.004, 0.003, 0.003), materials.frame, "frame-top", [0, 0.004, panelDepth / 2]));
      panel.add(mesh(new THREE.BoxGeometry(panelWidth + 0.004, 0.003, 0.003), materials.frame, "frame-bottom", [0, 0.004, -panelDepth / 2]));
      panel.add(mesh(new THREE.BoxGeometry(0.003, 0.003, panelDepth), materials.frame, "frame-left", [-panelWidth / 2, 0.004, 0]));
      panel.add(mesh(new THREE.BoxGeometry(0.003, 0.003, panelDepth), materials.frame, "frame-right", [panelWidth / 2, 0.004, 0]));
      for (let cell = -1; cell <= 1; cell++) {
        panel.add(mesh(new THREE.BoxGeometry(0.001, 0.001, panelDepth * 0.9), materials.frame, "cell-divider", [cell * panelWidth / 4, 0.006, 0]));
      }
      group.add(panel);
    }
  }
  group.add(mesh(new THREE.BoxGeometry(0.116, 0.004, 0.004), materials.frame, "support-x", [0, -0.003, 0]));
  group.add(mesh(new THREE.BoxGeometry(0.004, 0.004, 0.074), materials.frame, "support-z", [0, -0.003, 0]));
  group.add(mesh(new THREE.BoxGeometry(0.008, 0.012, 0.008), materials.bracket, "bracket-left", [-0.045, -0.009, 0]));
  group.add(mesh(new THREE.BoxGeometry(0.008, 0.012, 0.008), materials.bracket, "bracket-right", [0.045, -0.009, 0]));
  return group;
}

function tree(level) {
  const group = new THREE.Group();
  group.name = `tree-${level}`;
  const sizes = {
    sapling: { trunk: 0.16, canopy: 0.09, clusters: 1 },
    young: { trunk: 0.24, canopy: 0.13, clusters: 2 },
    medium: { trunk: 0.34, canopy: 0.18, clusters: 4 },
    mature: { trunk: 0.48, canopy: 0.24, clusters: 7 },
  };
  const size = sizes[level];
  group.add(mesh(new THREE.CylinderGeometry(0.012, 0.018, size.trunk, 7), materials.trunk, "trunk", [0, size.trunk / 2, 0]));
  const branchCount = level === "sapling" ? 2 : level === "young" ? 3 : 5;
  for (let index = 0; index < branchCount; index++) {
    const angle = index * Math.PI * 2 / branchCount;
    const branch = mesh(
      new THREE.CylinderGeometry(0.004, 0.008, size.trunk * 0.34, 5),
      materials.branch,
      `branch-${index}`,
      [
        Math.cos(angle) * size.trunk * 0.14,
        size.trunk * (0.65 + (index % 2) * 0.08),
        Math.sin(angle) * size.trunk * 0.14,
      ],
      [Math.PI / 2.8, angle, 0],
    );
    group.add(branch);
  }
  for (let index = 0; index < size.clusters; index++) {
    const angle = index * 2.399;
    const radius = size.canopy * (index === 0 ? 0 : 0.36);
    const canopy = mesh(
      new THREE.IcosahedronGeometry(size.canopy * (index === 0 ? 0.76 : 0.52), 1),
      index % 2 ? materials.canopyLight : materials.canopy,
      `canopy-${index}`,
      [
        Math.cos(angle) * radius,
        size.trunk * (0.82 + (index % 3) * 0.08),
        Math.sin(angle) * radius,
      ],
    );
    group.add(canopy);
  }
  return group;
}

function electricBus() {
  const group = new THREE.Group();
  group.name = "electric-bus";
  group.add(mesh(new THREE.BoxGeometry(0.085, 0.032, 0.028), materials.busBody, "bus-body", [0, 0.023, 0]));
  group.add(mesh(new THREE.BoxGeometry(0.073, 0.008, 0.029), materials.busAccent, "bus-roof-accent", [0, 0.043, 0]));
  for (let index = 0; index < 5; index++) {
    const x = -0.032 + index * 0.016;
    group.add(mesh(new THREE.BoxGeometry(0.012, 0.013, 0.002), materials.window, "side-window-left", [x, 0.028, -0.015]));
    group.add(mesh(new THREE.BoxGeometry(0.012, 0.013, 0.002), materials.window, "side-window-right", [x, 0.028, 0.015]));
  }
  group.add(mesh(new THREE.BoxGeometry(0.002, 0.017, 0.018), materials.window, "front-window", [0.043, 0.027, 0]));
  group.add(mesh(new THREE.BoxGeometry(0.010, 0.022, 0.002), materials.busAccent, "door-left", [-0.012, 0.018, -0.015]));
  group.add(mesh(new THREE.BoxGeometry(0.010, 0.022, 0.002), materials.busAccent, "door-right", [-0.012, 0.018, 0.015]));
  for (const x of [-0.027, 0.027]) {
    for (const z of [-0.014, 0.014]) {
      group.add(mesh(new THREE.CylinderGeometry(0.006, 0.006, 0.004, 12), materials.wheel, "wheel", [x, 0.008, z], [Math.PI / 2, 0, 0]));
    }
  }
  group.add(mesh(new THREE.BoxGeometry(0.002, 0.006, 0.007), materials.headlight, "headlight-left", [0.044, 0.019, -0.008]));
  group.add(mesh(new THREE.BoxGeometry(0.002, 0.006, 0.007), materials.headlight, "headlight-right", [0.044, 0.019, 0.008]));
  return group;
}

function chargingStation() {
  const group = new THREE.Group();
  group.name = "ev-charging-station";
  group.add(mesh(new THREE.BoxGeometry(0.025, 0.008, 0.025), materials.bracket, "base", [0, 0.004, 0]));
  group.add(mesh(new THREE.BoxGeometry(0.022, 0.052, 0.014), materials.chargingBody, "charging-unit", [0, 0.034, 0]));
  group.add(mesh(new THREE.BoxGeometry(0.013, 0.016, 0.002), materials.screen, "screen", [0, 0.046, -0.008]));
  group.add(mesh(new THREE.BoxGeometry(0.007, 0.006, 0.004), materials.chargingAccent, "connector", [0.014, 0.029, -0.009]));
  const cableCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(0.012, 0.027, -0.011),
    new THREE.Vector3(0.023, 0.020, -0.015),
    new THREE.Vector3(0.018, 0.006, -0.019),
  ]);
  group.add(mesh(new THREE.TubeGeometry(cableCurve, 8, 0.002, 5, false), materials.cable, "charging-cable"));
  group.add(mesh(new THREE.BoxGeometry(0.007, 0.005, 0.003), materials.chargingAccent, "status-light", [0, 0.058, -0.008]));
  return group;
}

async function exportAsset(name, object) {
  object.updateMatrixWorld(true);
  const exporter = new GLTFExporter();
  const data = await exporter.parseAsync(object, { binary: true, onlyVisible: true });
  writeFileSync(resolve(outputDirectory, `${name}.glb`), Buffer.from(data));
  console.log(`created ${name}.glb (${Buffer.byteLength(Buffer.from(data))} bytes)`);
}

await exportAsset("solar-array", solarArray());
await exportAsset("tree-sapling", tree("sapling"));
await exportAsset("tree-young", tree("young"));
await exportAsset("tree-medium", tree("medium"));
await exportAsset("tree-mature", tree("mature"));
await exportAsset("electric-bus", electricBus());
await exportAsset("ev-charging-station", chargingStation());
