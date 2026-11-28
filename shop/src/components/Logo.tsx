// A market stall (duka): a striped, scalloped awning over an open counter.
export default function Logo({ className = "h-9 w-9" }: { className?: string }) {
  const stripes = [0, 1, 2, 3];
  return (
    <svg viewBox="0 0 36 36" className={className} aria-hidden>
      <rect width="36" height="36" rx="10" fill="#F4B23E" />
      {stripes.map((i) => (
        <g key={i} fill={i % 2 ? "#FFFFFF" : "#1B2340"}>
          <rect x={7 + i * 5.5} y="7" width="5.5" height="6.5" />
          <circle cx={9.75 + i * 5.5} cy="13.5" r="2.75" />
        </g>
      ))}
      <path d="M9.5 18.5V28.5h17V18.5M9.5 23.5h17" fill="none" stroke="#1B2340" strokeWidth="2.2" strokeLinejoin="round" />
    </svg>
  );
}
