import { ArrowRight } from "lucide-react";

/**
 * Primary CTA pill adapted from unlock/Brand.jsx:
 * yellow capsule, bold navy uppercase label, circular navy disc on the right with icon.
 */
export default function PrimaryPill({
  children,
  loading = false,
  icon: Icon = ArrowRight,
  size = "md", // "md" | "sm"
  className = "",
  ...props
}) {
  const isSm = size === "sm";
  return (
    <button
      {...props}
      className={`group inline-flex items-center justify-between rounded-full bg-school-yellow text-school-navy font-extrabold tracking-[0.03em] uppercase transition-[background-color,transform,opacity] duration-200 ease-out hover:bg-school-yellow-hover active:scale-[0.98] disabled:opacity-45 disabled:active:scale-100 disabled:cursor-not-allowed focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-school-yellow/40 ${
        isSm ? "gap-2.5 pl-4 pr-1 py-1 text-[11px] sm:text-xs" : "gap-4 pl-5 pr-1.5 py-1.5 text-xs sm:text-sm"
      } ${className}`}
    >
      <span className="truncate">{children}</span>
      <span
        className={`grid rounded-full place-items-center bg-school-navy text-white shrink-0 transition-transform duration-300 ease-out group-hover:translate-x-0.5 ${
          isSm ? "w-7 h-7" : "w-9 h-9"
        }`}
      >
        {loading ? (
          <span
            className={`border-2 rounded-full border-white/30 border-t-white animate-spin ${
              isSm ? "w-3.5 h-3.5" : "w-4 h-4"
            }`}
          />
        ) : (
          <Icon className={isSm ? "w-3.5 h-3.5" : "w-4 h-4"} strokeWidth={2.5} />
        )}
      </span>
    </button>
  );
}
