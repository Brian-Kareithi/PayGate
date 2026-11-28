const STYLES: Record<string, { cls: string; label: string }> = {
  pending: { cls: "bg-marigold-soft text-foreground", label: "Waiting for PIN" },
  succeeded: { cls: "bg-pay-soft text-pay", label: "Paid" },
  failed: { cls: "bg-danger-soft text-danger", label: "Failed" },
  expired: { cls: "bg-line text-muted", label: "Expired" },
};

export default function StatusBadge({ status }: { status: string }) {
  const s = STYLES[status] ?? STYLES.expired;
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ${s.cls}`}>
      <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-current" />
      {s.label}
    </span>
  );
}
