"use client";

import {
  Component,
  Suspense,
  useEffect,
  useMemo,
  useRef,
  type ErrorInfo,
  type ReactNode,
} from "react";
import { Instance, Instances, useGLTF } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";

export interface InterventionAssetTransform {
  position: [number, number, number];
  rotation: [number, number, number];
  scale: number | [number, number, number];
  phase?: number;
}

interface AssetInstancesProps {
  path: string;
  transforms: InterventionAssetTransform[];
  visibleCount: number;
  fallback: ReactNode;
  animateSway?: boolean;
}

interface ErrorBoundaryProps {
  children: ReactNode;
  fallback: ReactNode;
}

class AssetErrorBoundary extends Component<ErrorBoundaryProps, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Intervention asset failed to load; using procedural fallback.", error, info);
  }

  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}

function AssetInstancedMesh({
  geometry,
  material,
  source,
  transforms,
  visibleCount,
  animateSway,
  meshName,
}: {
  geometry: THREE.BufferGeometry;
  material: THREE.Material;
  source: {
    position: THREE.Vector3;
    quaternion: THREE.Quaternion;
    scale: THREE.Vector3;
  };
  transforms: InterventionAssetTransform[];
  visibleCount: number;
  animateSway: boolean;
  meshName: string;
}) {
  const meshRef = useRef<THREE.InstancedMesh>(null);
  const invalidate = useThree((state) => state.invalidate);
  const sourceMatrix = useMemo(
    () => new THREE.Matrix4().compose(source.position, source.quaternion, source.scale),
    [source.position, source.quaternion, source.scale],
  );

  useEffect(() => {
    const mesh = meshRef.current;
    if (!mesh) return;
    const transform = new THREE.Object3D();
    const matrix = new THREE.Matrix4();
    const apply = (instance: InterventionAssetTransform, index: number) => {
      transform.position.set(...instance.position);
      transform.rotation.set(...instance.rotation);
      if (typeof instance.scale === "number") transform.scale.setScalar(instance.scale);
      else transform.scale.set(...instance.scale);
      transform.updateMatrix();
      matrix.multiplyMatrices(transform.matrix, sourceMatrix);
      mesh.setMatrixAt(index, matrix);
    };
    // Apply the current simulation-year transforms directly. The timeline
    // updates faster than a decorative tween can finish, so restarting one on
    // every tick prevents tree growth and vehicle movement from catching up.
    transforms.forEach(apply);
    mesh.instanceMatrix.needsUpdate = true;
    mesh.computeBoundingSphere();
    invalidate();
  }, [invalidate, sourceMatrix, transforms]);

  useEffect(() => {
    const mesh = meshRef.current;
    if (!mesh) return;
    mesh.count = visibleCount;
    mesh.instanceMatrix.needsUpdate = true;
    mesh.computeBoundingSphere();
    invalidate();
  }, [invalidate, visibleCount]);

  useFrame((state) => {
    if (!animateSway || !meshName.startsWith("canopy")) return;
    const mesh = meshRef.current;
    if (!mesh) return;
    const transform = new THREE.Object3D();
    const matrix = new THREE.Matrix4();
    const time = state.clock.elapsedTime;
    transforms.forEach((instance, index) => {
      const phase = instance.phase ?? index;
      transform.position.set(...instance.position);
      transform.rotation.set(
        instance.rotation[0],
        instance.rotation[1],
        instance.rotation[2] + Math.sin(time * 0.72 + phase) * 0.012,
      );
      if (typeof instance.scale === "number") transform.scale.setScalar(instance.scale);
      else transform.scale.set(...instance.scale);
      transform.updateMatrix();
      matrix.multiplyMatrices(transform.matrix, sourceMatrix);
      mesh.setMatrixAt(index, matrix);
    });
    mesh.instanceMatrix.needsUpdate = true;
    invalidate();
  });

  return (
    <instancedMesh
      ref={meshRef}
      args={[geometry, material, transforms.length]}
      castShadow
      receiveShadow
    />
  );
}

function GLTFAssetInstances({
  path,
  transforms,
  visibleCount,
  animateSway,
}: Omit<AssetInstancesProps, "fallback">) {
  const gltf = useGLTF(path);
  const meshes = useMemo(() => {
    const result: {
      mesh: THREE.Mesh;
      material: THREE.Material;
      position: THREE.Vector3;
      quaternion: THREE.Quaternion;
      scale: THREE.Vector3;
    }[] = [];
    gltf.scene.updateWorldMatrix(true, true);
    gltf.scene.traverse((object) => {
      if (!(object instanceof THREE.Mesh) || Array.isArray(object.material)) return;
      const position = new THREE.Vector3();
      const quaternion = new THREE.Quaternion();
      const scale = new THREE.Vector3();
      object.matrixWorld.decompose(position, quaternion, scale);
      result.push({ mesh: object, material: object.material, position, quaternion, scale });
    });
    return result;
  }, [gltf.scene]);

  return (
    <group>
      {meshes.map(({ mesh, material, position, quaternion, scale }, meshIndex) => (
        <AssetInstancedMesh
          key={`${mesh.name}-${meshIndex}`}
          geometry={mesh.geometry}
          material={material}
          source={{ position, quaternion, scale }}
          transforms={transforms}
          visibleCount={visibleCount}
          animateSway={animateSway ?? false}
          meshName={mesh.name}
        />
      ))}
    </group>
  );
}

function AssetInstances(props: AssetInstancesProps) {
  return (
    <AssetErrorBoundary fallback={props.fallback}>
      <Suspense fallback={props.fallback}>
        <GLTFAssetInstances
          path={props.path}
          transforms={props.transforms}
          visibleCount={props.visibleCount}
          animateSway={props.animateSway}
        />
      </Suspense>
    </AssetErrorBoundary>
  );
}

function fallbackTransform(transform: InterventionAssetTransform) {
  return {
    position: transform.position,
    rotation: transform.rotation,
    scale: transform.scale,
  };
}

function ProceduralSolarFallback({
  transforms,
  visibleCount,
}: {
  transforms: InterventionAssetTransform[];
  visibleCount: number;
}) {
  return (
    <group>
      <Instances range={visibleCount} limit={transforms.length} castShadow>
        <boxGeometry args={[0.116, 0.006, 0.074]} />
        <meshPhysicalMaterial color="#173f58" roughness={0.32} metalness={0.34} clearcoat={0.7} />
        {transforms.map((transform, index) => <Instance key={index} {...fallbackTransform(transform)} />)}
      </Instances>
      <Instances range={visibleCount} limit={transforms.length}>
        <boxGeometry args={[0.118, 0.003, 0.003]} />
        <meshStandardMaterial color="#b8c2c5" roughness={0.38} metalness={0.72} />
        {transforms.map((transform, index) => (
          <Instance key={index} position={[transform.position[0], transform.position[1] + 0.006, transform.position[2]]}
            rotation={transform.rotation} scale={transform.scale} />
        ))}
      </Instances>
    </group>
  );
}

function ProceduralTreeFallback({
  transforms,
  visibleCount,
}: {
  transforms: InterventionAssetTransform[];
  visibleCount: number;
}) {
  return (
    <group>
      <Instances range={visibleCount} limit={transforms.length} castShadow>
        <cylinderGeometry args={[0.012, 0.018, 0.24, 7]} />
        <meshStandardMaterial color="#76533b" roughness={0.95} />
        {transforms.map((transform, index) => (
          <Instance key={index} position={[transform.position[0], transform.position[1] + 0.12, transform.position[2]]}
            rotation={transform.rotation} scale={transform.scale} />
        ))}
      </Instances>
      <Instances range={visibleCount} limit={transforms.length} castShadow>
        <icosahedronGeometry args={[0.18, 1]} />
        <meshStandardMaterial color="#39785b" roughness={0.88} />
        {transforms.map((transform, index) => (
          <Instance key={index} position={[transform.position[0], transform.position[1] + 0.25, transform.position[2]]}
            rotation={transform.rotation} scale={transform.scale} />
        ))}
      </Instances>
    </group>
  );
}

function ProceduralBusFallback({
  transforms,
  visibleCount,
}: {
  transforms: InterventionAssetTransform[];
  visibleCount: number;
}) {
  return (
    <group>
      <Instances range={visibleCount} limit={transforms.length} castShadow>
        <boxGeometry args={[0.085, 0.032, 0.028]} />
        <meshStandardMaterial color="#dce7e6" roughness={0.36} metalness={0.15} />
        {transforms.map((transform, index) => (
          <Instance key={index} position={[transform.position[0], transform.position[1] + 0.023, transform.position[2]]}
            rotation={transform.rotation} scale={transform.scale} />
        ))}
      </Instances>
      <Instances range={visibleCount} limit={transforms.length}>
        <boxGeometry args={[0.012, 0.013, 0.002]} />
        <meshStandardMaterial color="#18343d" roughness={0.2} metalness={0.42} />
        {transforms.map((transform, index) => (
          <Instance key={index} position={[transform.position[0], transform.position[1] + 0.028, transform.position[2] - 0.015]}
            rotation={transform.rotation} scale={transform.scale} />
        ))}
      </Instances>
      <Instances range={visibleCount} limit={transforms.length} castShadow>
        <cylinderGeometry args={[0.006, 0.006, 0.004, 12]} />
        <meshStandardMaterial color="#2f3839" roughness={0.82} />
        {transforms.map((transform, index) => (
          <Instance key={index} position={[transform.position[0] - 0.027, transform.position[1] + 0.008, transform.position[2] - 0.014]}
            rotation={[Math.PI / 2, transform.rotation[1], transform.rotation[2]]} scale={transform.scale} />
        ))}
      </Instances>
    </group>
  );
}

function ProceduralChargingFallback({
  transforms,
  visibleCount,
}: {
  transforms: InterventionAssetTransform[];
  visibleCount: number;
}) {
  return (
    <group>
      <Instances range={visibleCount} limit={transforms.length} castShadow>
        <boxGeometry args={[0.022, 0.052, 0.014]} />
        <meshStandardMaterial color="#edf3f1" roughness={0.42} metalness={0.12} />
        {transforms.map((transform, index) => (
          <Instance key={index} position={[transform.position[0], transform.position[1] + 0.034, transform.position[2]]}
            rotation={transform.rotation} scale={transform.scale} />
        ))}
      </Instances>
      <Instances range={visibleCount} limit={transforms.length}>
        <boxGeometry args={[0.013, 0.016, 0.002]} />
        <meshStandardMaterial color="#69b6d0" roughness={0.25} metalness={0.28} />
        {transforms.map((transform, index) => (
          <Instance key={index} position={[transform.position[0], transform.position[1] + 0.046, transform.position[2] - 0.008]}
            rotation={transform.rotation} scale={transform.scale} />
        ))}
      </Instances>
    </group>
  );
}

export function SolarArrayInstances({
  transforms,
  visibleCount,
}: {
  transforms: InterventionAssetTransform[];
  visibleCount: number;
}) {
  return (
    <AssetInstances
      path="/assets/interventions/solar-array.glb"
      transforms={transforms}
      visibleCount={visibleCount}
      fallback={<ProceduralSolarFallback transforms={transforms} visibleCount={visibleCount} />}
    />
  );
}

export function TreeAssetInstances({
  stage,
  transforms,
  visibleCount,
}: {
  stage: "sapling" | "young" | "medium" | "mature";
  transforms: InterventionAssetTransform[];
  visibleCount: number;
}) {
  return (
    <AssetInstances
      path={`/assets/interventions/tree-${stage}.glb`}
      transforms={transforms}
      visibleCount={visibleCount}
      animateSway={true}
      fallback={<ProceduralTreeFallback transforms={transforms} visibleCount={visibleCount} />}
    />
  );
}

export function BusAssetInstances({
  transforms,
  visibleCount,
}: {
  transforms: InterventionAssetTransform[];
  visibleCount: number;
}) {
  return (
    <AssetInstances
      path="/assets/interventions/electric-bus.glb"
      transforms={transforms}
      visibleCount={visibleCount}
      fallback={<ProceduralBusFallback transforms={transforms} visibleCount={visibleCount} />}
    />
  );
}

export function ChargingStationInstances({
  transforms,
  visibleCount,
}: {
  transforms: InterventionAssetTransform[];
  visibleCount: number;
}) {
  return (
    <AssetInstances
      path="/assets/interventions/ev-charging-station.glb"
      transforms={transforms}
      visibleCount={visibleCount}
      fallback={<ProceduralChargingFallback transforms={transforms} visibleCount={visibleCount} />}
    />
  );
}
