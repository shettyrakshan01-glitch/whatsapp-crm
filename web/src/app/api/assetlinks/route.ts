import { NextResponse } from "next/server";

export const dynamic = "force-dynamic";

export async function GET() {
  const packageName =
    process.env.TWA_PACKAGE_NAME?.trim() || "com.pulsedesk.crm.twa";
  const rawFingerprints =
    process.env.TWA_SHA256_FINGERPRINT?.trim() ||
    "00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00:00";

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
