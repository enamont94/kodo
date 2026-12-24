const styles = {
  primary: "btn btnPrimary",
  outline: "btn btnOutline",
  ghost: "btn btnGhost",
  danger: "btn btnDanger",
};
export type Variant = keyof typeof styles;
export function Button({
  variant = "primary",
  className = "",
  type = "button",
  ...props
}: React.ComponentProps<"button"> & { variant?: Variant }) {
  return (
    <button
      type={type}
      className={styles[variant] + " " + className}
      {...props}
    />
  );
}
/** Square icon-only button. The label is mandatory. */
export function IconButton({
  label,
  className = "",
  ...props
}: React.ComponentProps<"button"> & { label: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={"iconBtn " + className}
      {...props}
    />
  );
}
