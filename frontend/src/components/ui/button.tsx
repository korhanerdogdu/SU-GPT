import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

/**
 * One solid primary per view (docs/design_system.md § Hierarchy). Everything else is outline,
 * subtle or ghost. Every button presses in by 2 % on the spring easing — the shared tactile cue.
 */
const buttonVariants = cva(
  "inline-flex select-none items-center justify-center gap-2 whitespace-nowrap rounded-xl text-sm font-semibold transition-[background-color,color,border-color,box-shadow,transform,filter] duration-fast ease-standard active:scale-[0.98] active:duration-instant disabled:pointer-events-none disabled:opacity-45 [&_svg]:h-4 [&_svg]:w-4",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground shadow-sm hover:bg-blue-600 hover:shadow-primary",
        accent: "bg-accent text-accent-foreground shadow-sm hover:brightness-105",
        destructive: "bg-destructive text-destructive-foreground hover:brightness-110",
        outline: "border border-border-strong bg-card text-foreground hover:border-primary/50 hover:bg-primary-subtle",
        subtle: "bg-primary-subtle text-primary-emphasis hover:bg-primary/15",
        secondary: "bg-muted text-foreground hover:bg-border",
        ghost: "text-muted-foreground hover:bg-muted hover:text-foreground",
        link: "text-primary-emphasis underline-offset-4 hover:underline",
        inverse: "bg-white text-night shadow-sm hover:bg-blue-50",
      },
      size: {
        default: "h-10 px-4",
        sm: "h-9 rounded-lg px-3 text-[0.8125rem]",
        lg: "h-11 px-6",
        xl: "h-12 px-6 text-base",
        icon: "h-10 w-10",
        "icon-sm": "h-9 w-9 rounded-lg",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  }
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  asChild?: boolean;
}

const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild = false, ...props }, ref) => {
    const Comp = asChild ? Slot : "button";
    return (
      <Comp
        className={cn(buttonVariants({ variant, size, className }))}
        ref={ref}
        {...props}
      />
    );
  }
);
Button.displayName = "Button";

export { Button, buttonVariants };
