"use client";

import { useFormStatus } from "react-dom";

interface ActionSubmitButtonProps {
  label: string;
  pendingLabel?: string;
  className?: string;
}

export function ActionSubmitButton({
  label,
  pendingLabel = "Encolando...",
  className = "",
}: ActionSubmitButtonProps) {
  const { pending } = useFormStatus();

  return (
    <button
      type="submit"
      disabled={pending}
      className={`${className} ${pending ? "cursor-wait opacity-60" : ""}`}
    >
      {pending ? pendingLabel : label}
    </button>
  );
}
