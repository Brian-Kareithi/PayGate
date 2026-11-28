import { listPayments, PayGateError } from "@/lib/paygate";

export async function GET(req: Request) {
  const status = new URL(req.url).searchParams.get("status") ?? undefined;
  try {
    return Response.json(await listPayments({ status, limit: 50 }));
  } catch (e) {
    const err = e instanceof PayGateError ? e : new PayGateError(500, "Unexpected error");
    return Response.json({ error: err.message }, { status: err.status });
  }
}
