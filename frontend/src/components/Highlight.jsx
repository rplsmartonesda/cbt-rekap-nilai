/** Yellow highlight block behind a key heading word (signature SMK Antartika 1 style). */
export default function Highlight({ children, className = "" }) {
  return (
    <span
      className={`inline-block px-[0.2em] pb-[0.04em] rounded-[0.18em] bg-school-yellow text-school-navy [box-decoration-break:clone] ${className}`}
    >
      {children}
    </span>
  );
}
