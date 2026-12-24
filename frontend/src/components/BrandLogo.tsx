import { cn } from "../lib/utils";

interface BrandLogoProps {
  className?: string;
  showWordmark?: boolean;
}

/** Minimal geometric mark combining repository branch lines with a magnifying lens. */
export function BrandLogo({ className, showWordmark = true }: BrandLogoProps) {
  return (
    <span className={cn("inline-flex items-center gap-2 select-none", className)}>
      <svg
        width="20"
        height="20"
        viewBox="0 0 24 24"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
        className="shrink-0"
      >
        <rect
          x="2.5"
          y="2.5"
          width="19"
          height="19"
          rx="4"
          stroke="currentColor"
          strokeOpacity="0.28"
          strokeWidth="1.5"
        />
        <circle cx="10.75" cy="10.75" r="4.25" stroke="var(--accent)" strokeWidth="1.7" />
        <path
          d="M14 14L17.25 17.25"
          stroke="var(--accent)"
          strokeWidth="1.7"
          strokeLinecap="round"
        />
        <path
          d="M9.2 9.4L8.1 10.75L9.2 12.1M12.3 9.4L13.4 10.75L12.3 12.1"
          stroke="currentColor"
          strokeWidth="1.35"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      {showWordmark && (
        <span className="text-[13px] font-semibold tracking-tight text-text">
          repolens
        </span>
      )}
    </span>
  );
}
