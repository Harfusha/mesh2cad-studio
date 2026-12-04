(() => {
  type Point3 = [number, number, number];

  function isFinitePoint3(value: unknown): value is Point3 {
    return Array.isArray(value) && value.length === 3
      && value.every(component => typeof component === 'number' && Number.isFinite(component));
  }

  function rotateVector(vector: unknown, anglesDegrees: unknown): Point3 {
    if (!isFinitePoint3(vector) || !isFinitePoint3(anglesDegrees)) {
      throw new TypeError('Vector and Euler angles must each contain three finite numbers.');
    }
    const [xDegrees, yDegrees, zDegrees] = anglesDegrees;
    const x = xDegrees * Math.PI / 180;
    const y = yDegrees * Math.PI / 180;
    const z = zDegrees * Math.PI / 180;
    const [vx, vy, vz] = vector;
    const ax: Point3 = [vx, Math.cos(x) * vy - Math.sin(x) * vz, Math.sin(x) * vy + Math.cos(x) * vz];
    const by: Point3 = [Math.cos(y) * ax[0] + Math.sin(y) * ax[2], ax[1], -Math.sin(y) * ax[0] + Math.cos(y) * ax[2]];
    return [Math.cos(z) * by[0] - Math.sin(z) * by[1], Math.sin(z) * by[0] + Math.cos(z) * by[1], by[2]];
  }

  const root = globalThis as typeof globalThis & { Scan2CADCleanMath?: { rotateVector: typeof rotateVector } };
  root.Scan2CADCleanMath = { rotateVector };
})();
