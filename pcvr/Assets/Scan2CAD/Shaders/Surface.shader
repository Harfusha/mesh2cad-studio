Shader "Scan2CAD/Surface"
{
    Properties
    {
        _Color ("Surface Color", Color) = (0.14, 0.74, 1, 0.85)
    }
    SubShader
    {
        Tags { "Queue"="Transparent" "RenderType"="Transparent" "IgnoreProjector"="True" }
        ZWrite On
        ZTest LEqual
        Cull Off
        Blend SrcAlpha OneMinusSrcAlpha
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #include "UnityCG.cginc"

            fixed4 _Color;
            struct appdata
            {
                float4 vertex : POSITION;
                float3 normal : NORMAL;
            };
            struct v2f
            {
                float4 position : SV_POSITION;
                float3 worldNormal : TEXCOORD0;
            };
            v2f vert(appdata v)
            {
                v2f o;
                o.position = UnityObjectToClipPos(v.vertex);
                o.worldNormal = UnityObjectToWorldNormal(v.normal);
                return o;
            }
            fixed4 frag(v2f i) : SV_Target
            {
                float3 normal = normalize(i.worldNormal);
                float facing = abs(dot(normal, normalize(float3(0.4, 0.8, 0.4))));
                float shade = 0.38 + 0.62 * facing;
                return fixed4(_Color.rgb * shade, _Color.a);
            }
            ENDCG
        }
    }
    FallBack "Unlit/Color"
}
