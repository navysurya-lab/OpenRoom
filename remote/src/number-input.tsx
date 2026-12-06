import {useState, type ComponentPropsWithoutRef} from 'react';

type Props = Omit<ComponentPropsWithoutRef<'input'>,
  'type' | 'value' | 'defaultValue' | 'onChange' | 'onBlur' | 'onKeyDown' | 'min' | 'max'> & {
  value: number;
  onValueChange: (value: number) => void;
  min?: number;
  max?: number;
  commitOnBlur?: boolean;
};

export function NumberInput({value, onValueChange, min, max, commitOnBlur, ...props}: Props) {
  const [draft, setDraft] = useState<string | null>(null);

  function publish(input: HTMLInputElement) {
    const next = input.valueAsNumber;
    if (Number.isFinite(next) && next >= (min ?? -Infinity) && next <= (max ?? Infinity) && next !== value) {
      onValueChange(next);
    }
  }

  return <input
    {...props}
    type="number"
    min={min}
    max={max}
    value={draft ?? value}
    onChange={event => {
      setDraft(event.currentTarget.value);
      if (!commitOnBlur) publish(event.currentTarget);
    }}
    onBlur={event => {
      if (commitOnBlur && draft !== null) publish(event.currentTarget);
      setDraft(null);
    }}
    onKeyDown={event => {
      if (event.key === 'Enter') event.currentTarget.blur();
    }}
  />;
}
