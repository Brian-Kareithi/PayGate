import type { NextRequest } from "next/server";
import { getPayment, PayGateError } from "@/lib/paygate";

export async function GET(_req: NextRequest, ctx: RouteContext<"/api/payments/[id]">) {
  const { id } = await ctx.params;
  try {
    return Response.json(await getPayment(id));
  } catch (e) {
    const err = e instanceof PayGateError ? e : new PayGateError(500, "Unexpected error");
    return Response.json({ error: err.message }, { status: err.status });
  }
}
