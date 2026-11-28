Shader "Scan2CAD/DeviationHeatmap"
{
    Properties
    {
        _ToleranceMm ("Tolerance Band (+/- mm)", Float) = 0.05
        _MaxDeviationMm ("Max Range (mm)", Float) = 1.0
        _InTolColor ("In Tolerance (Nominal)", Color) = (0.1, 0.9, 0.2, 1.0)
        _ExcessColor ("Excess Material", Color) = (0.95, 0.15, 0.1, 1.0)
        _UnderColor ("Undercut Material", Color) = (0.1, 0.4, 0.95, 1.0)
    }
    SubShader
    {
        Tags { "RenderType"="Opaque" "Queue"="Geometry" }
        LOD 200

        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"

            float _ToleranceMm;
            float _MaxDeviationMm;
            fixed4 _InTolColor;
            fixed4 _ExcessColor;
            fixed4 _UnderColor;

            struct appdata
            {
                float4 vertex : POSITION;
                float3 normal : NORMAL;
                float4 color : COLOR; // color.r stores signed deviation in mm
            };

            struct v2f
            {
                float4 pos : SV_POSITION;
                fixed4 col : COLOR;
                float3 worldNormal : TEXCOORD0;
            };

            v2f vert(appdata v)
            {
                v2f o;
                o.pos = UnityObjectToClipPos(v.vertex);
                o.worldNormal = UnityObjectToWorldNormal(v.normal);

                float dev = v.color.r;
                float absDev = abs(dev);

                fixed4 mappedColor;
                if (v.color.g < 0.5)
                {
                    mappedColor = fixed4(0.28, 0.28, 0.28, 1.0);
                }
                else if (absDev <= _ToleranceMm)
                {
                    mappedColor = _InTolColor;
                }
                else if (dev > _ToleranceMm)
                {
                    float t = saturate((dev - _ToleranceMm) / max(0.001, _MaxDeviationMm - _ToleranceMm));
                    mappedColor = lerp(_InTolColor, _ExcessColor, t);
                }
                else
                {
                    float t = saturate((-dev - _ToleranceMm) / max(0.001, _MaxDeviationMm - _ToleranceMm));
                    mappedColor = lerp(_InTolColor, _UnderColor, t);
                }

                o.col = mappedColor;
                return o;
            }

            fixed4 frag(v2f i) : SV_Target
            {
                // Simple directional diffuse lighting for 3D depth perception in VR
                float3 lightDir = normalize(float3(0.5, 1.0, -0.5));
                float ndotl = max(0.35, dot(normalize(i.worldNormal), lightDir));
                return fixed4(i.col.rgb * ndotl, i.col.a);
            }
            ENDCG
        }
    }
    FallBack "Diffuse"
}
