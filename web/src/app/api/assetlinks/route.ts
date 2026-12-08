import { NextResponse } from "next/server";

export const dynamic = "force-dynamic";

export async function GET() {
  const packageName =
    process.env.TWA_PACKAGE_NAME?.trim() || "com.onrender.whatsapp_crm_1_0zvh.twa";
  const rawFingerprints =
    process.env.TWA_SHA256_FINGERPRINT?.trim() ||
    "E0:40:3A:1C:5E:B9:57:5F:AA:C2:BA:43:72:CF:C5:01:16:CB:79:A7:8B:CB:4F:92:A8:86:74:8E:EF:42:E3:25";

  const fingerprints = rawFingerprints
    .split(",")
    .map((fp) => fp.trim())
    .filter(Boolean);

  return NextResponse.json([
    {
      relation: ["delegate_permission/common.handle_all_urls"],
      target: {
        namespace: "android_app",
        package_name: packageName,
        sha256_cert_fingerprints: fingerprints,
      },
    },
  ]);
}
