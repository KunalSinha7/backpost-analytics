import { Search } from "lucide-react"
import { useId } from "react"

import { Input } from "@/components/ui/input"

interface SearchInputProps {
  placeholder: string
  value: string
  // The search actually applied to the query; differs from `value` while the
  // user is still typing.
  committedValue: string
  onChange: (value: string) => void
  onCommit: () => void
}

// Searches hit the API, so they apply on Enter (or the button), not on every
// keystroke. The hint makes that visible while typed text is unapplied (#45).
export function SearchInput({
  placeholder,
  value,
  committedValue,
  onChange,
  onCommit,
}: SearchInputProps) {
  const pending = value.trim() !== committedValue.trim()
  const hintId = useId()

  return (
    <div className="relative">
      <Input
        placeholder={placeholder}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        // isComposing: Enter that confirms an IME candidate is not a search.
        onKeyDown={(e) =>
          e.key === "Enter" && !e.nativeEvent.isComposing && onCommit()
        }
        aria-label={placeholder.replace(/…$/, "")}
        aria-describedby={pending ? hintId : undefined}
        className="w-48 pr-8"
      />
      <button
        type="button"
        onClick={onCommit}
        aria-label="Search"
        title="Search"
        className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
      >
        <Search className="h-4 w-4" />
      </button>
      <p
        id={hintId}
        aria-live="polite"
        className="absolute left-0 top-full mt-1 text-xs text-muted-foreground"
      >
        {pending ? "Press Enter to search" : ""}
      </p>
    </div>
  )
}
