// shadcn/ui — Button, adapté à la palette et aux cibles tactiles du lecteur
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { twMerge } from "tailwind-merge";
import type { ComponentProps } from "react";

const variants = cva(
  "inline-flex min-h-12 min-w-12 items-center justify-center gap-2 rounded-xl px-4 py-2 font-semibold transition-colors disabled:opacity-55 disabled:cursor-not-allowed",
  {
    variants: {
      variant: {
        primary: "bg-[var(--amber)] text-[#101b2b] hover:brightness-110",
        quiet: "bg-[var(--soft)] text-[var(--ink)] hover:brightness-110",
        ghost: "hover:bg-[var(--soft)]",
        danger: "bg-[var(--danger)] text-[#101b2b]",
      },
    },
    defaultVariants: { variant: "primary" },
  },
);
export function Button({
  variant,
  className,
  asChild,
  ...rest
}: ComponentProps<"button"> &
  VariantProps<typeof variants> & { asChild?: boolean }) {
  const Tag = asChild ? Slot : "button";
  return (
    <Tag className={twMerge(variants({ variant }), className)} {...rest} />
  );
}
