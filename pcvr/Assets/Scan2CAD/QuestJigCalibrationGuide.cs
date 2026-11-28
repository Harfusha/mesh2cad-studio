// Guided 3-point and 4-point probe touch calibration for the 3D printed Metrology Jig.
// Compensates VR tracking drift, validates 100mm physical scale, and establishes
// the physical-to-virtual metrology datum origin.
using System;
using System.Collections;
using System.Collections.Generic;
using UnityEngine;

namespace Scan2CAD.PCVR
{
    public sealed class QuestJigCalibrationGuide : MonoBehaviour
    {
        public enum CalibrationStep
        {
            Idle = 0,
            PromptSeat0 = 1,
            PromptSeatX = 2,
            PromptSeatY = 3,
            PromptSeatDiagonal = 4,
            Completed = 5,
            Failed = 6
        }

        [Header("Probe References")]
        [SerializeField] private Transform probeTip;
        [SerializeField] private QuestCalibrationSettings calibrationSettings;
        [SerializeField] private Transform jigRootAnchor;

        [Header("Guided State")]
        [SerializeField] private CalibrationStep currentStep = CalibrationStep.Idle;
        [SerializeField] private float nominalSpanMm = 100.0f;
        [SerializeField] private float maxAllowedErrorMm = 2.0f;

        [Header("Captured Points (in Tracking World Space, mm)")]
        private readonly List<Vector3> capturedPointsMm = new List<Vector3>();

        public CalibrationStep CurrentStep => currentStep;
        public bool IsCalibrated => currentStep == CalibrationStep.Completed;
        public int CapturedPointCount => capturedPointsMm.Count;

        public void StartCalibration()
        {
            capturedPointsMm.Clear();
            currentStep = CalibrationStep.PromptSeat0;
        }

        public void CaptureCurrentProbePoint()
        {
            if (probeTip == null)
            {
                currentStep = CalibrationStep.Failed;
                return;
            }

            // Unity world units are meters; convert to millimeters
            Vector3 pointMm = probeTip.position * 1000.0f;
            capturedPointsMm.Add(pointMm);

            switch (currentStep)
            {
                case CalibrationStep.PromptSeat0:
                    currentStep = CalibrationStep.PromptSeatX;
                    break;
                case CalibrationStep.PromptSeatX:
                    currentStep = CalibrationStep.PromptSeatY;
                    break;
                case CalibrationStep.PromptSeatY:
                    ValidateAndCompleteCalibration();
                    break;
                case CalibrationStep.PromptSeatDiagonal:
                    ValidateAndCompleteCalibration();
                    break;
                default:
                    break;
            }
        }

        public void ResetCalibration()
        {
            capturedPointsMm.Clear();
            currentStep = CalibrationStep.Idle;
            if (calibrationSettings != null)
            {
                calibrationSettings.isOpticallyCalibrated = false;
            }
        }

        private void ValidateAndCompleteCalibration()
        {
            if (capturedPointsMm.Count < 3)
            {
                currentStep = CalibrationStep.Failed;
                return;
            }

            Vector3 p0 = capturedPointsMm[0];
            Vector3 pX = capturedPointsMm[1];
            Vector3 pY = capturedPointsMm[2];

            float measuredSpanX = Vector3.Distance(p0, pX);
            float measuredSpanY = Vector3.Distance(p0, pY);

            float deltaX = Mathf.Abs(measuredSpanX - nominalSpanMm);
            float deltaY = Mathf.Abs(measuredSpanY - nominalSpanMm);

            if (deltaX > maxAllowedErrorMm || deltaY > maxAllowedErrorMm)
            {
                currentStep = CalibrationStep.Failed;
                return;
            }

            // Calculate coordinate axes of the physical jig
            Vector3 axisX = (pX - p0).normalized;
            Vector3 normalZ = Vector3.Cross(axisX, (pY - p0).normalized).normalized;
            Vector3 axisY = Vector3.Cross(normalZ, axisX).normalized;

            Quaternion jigRotation = Quaternion.LookRotation(axisX, normalZ);

            if (jigRootAnchor != null)
            {
                jigRootAnchor.position = p0 * 0.001f;
                jigRootAnchor.rotation = jigRotation;
            }

            if (calibrationSettings != null)
            {
                calibrationSettings.isOpticallyCalibrated = true;
            }

            currentStep = CalibrationStep.Completed;
        }

        public string GetStepInstruction()
        {
            switch (currentStep)
            {
                case CalibrationStep.PromptSeat0:
                    return "Dotkněte se hrotem sondy lůžka 0 (Počátek jig) a stiskněte spoušť";
                case CalibrationStep.PromptSeatX:
                    return "Dotkněte se hrotem sondy lůžka X (+100 mm) a stiskněte spoušť";
                case CalibrationStep.PromptSeatY:
                    return "Dotkněte se hrotem sondy lůžka Y (+100 mm) a stiskněte spoušť";
                case CalibrationStep.PromptSeatDiagonal:
                    return "Dotkněte se hrotem sondy lůžka XY (Diagonála) a stiskněte spoušť";
                case CalibrationStep.Completed:
                    return "Kalibrace prostoru dokončena. CAD model a heatmapa jsou přesně zarovnány.";
                case CalibrationStep.Failed:
                    return "Chyba kalibrace: naměřené rozteče neodpovídají 100 mm. Opakujte měření.";
                default:
                    return "Stiskněte Kalibrovat jig pro zahájení prostorové kalibrace";
            }
        }
    }
}
