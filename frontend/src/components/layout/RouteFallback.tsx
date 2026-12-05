import { LogoMark } from "@/components/brand/Logo";

/** Shown for the few hundred milliseconds a route chunk takes to arrive: the mark, thinking. */
export default function RouteFallback() {
  return (
    <div role="status" aria-label="adviSU" className="grid h-dvh w-full place-items-center bg-background">
      <LogoMark state="thinking" className="h-12 w-12 opacity-90" title="" />
    </div>
  );
}
