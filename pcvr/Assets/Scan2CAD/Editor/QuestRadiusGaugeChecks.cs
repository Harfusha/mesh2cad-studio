#nullable enable
using System;
using UnityEngine;

namespace Scan2CAD.EditorTools
{
    public static class QuestRadiusGaugeChecks
    {
        public static void Run()
        {
            var host = new GameObject("Radius gauge regression");
            try
            {
                var gauge = host.AddComponent<QuestRadiusGauge>();
                CheckDiameter(gauge, 0.001f);
                CheckDiameter(gauge, 0.1f);

                gauge.ResetGauge();
                gauge.RecordPoint(Vector3.zero);
                gauge.RecordPoint(Vector3.right);
                gauge.RecordPoint(Vector3.right * 2f);
                if (gauge.MeasuredDiameterMm != 0f)
                    throw new InvalidOperationException("Collinear inputs produced a diameter");
            }
            finally
            {
                UnityEngine.Object.DestroyImmediate(host);
            }

            Debug.Log("PCVR radius gauge checks passed");
        }

        private static void CheckDiameter(QuestRadiusGauge gauge, float radiusMeters)
        {
            gauge.ResetGauge();
            Vector3 center = new(0.25f, 0.5f, -0.75f);
            gauge.RecordPoint(center + Vector3.right * radiusMeters);
            gauge.RecordPoint(center + Vector3.up * radiusMeters);
            gauge.RecordPoint(center - Vector3.right * radiusMeters);

            float expectedDiameter = radiusMeters * 2000f;
            if (!(Mathf.Abs(gauge.MeasuredDiameterMm - expectedDiameter) < 0.001f) ||
                !(Vector3.Dot(gauge.CircleNormal, Vector3.forward) > 0.999f))
                throw new InvalidOperationException(
                    $"Expected {expectedDiameter} mm and a unit normal, got {gauge.MeasuredDiameterMm} mm.");
        }
    }
}
