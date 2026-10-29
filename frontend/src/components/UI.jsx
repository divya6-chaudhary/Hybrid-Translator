import React from "react";

export function Card({ children, className = "" }) {
  return (
    <div className={`card ${className}`}>
      {children}
    </div>
  );
}

export function Button({
  children,
  onClick,
  variant = "primary",
  disabled = false,
  type = "button",
  className = "",
}) {
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      className={`btn btn-${variant} ${className}`}
    >
      {children}
    </button>
  );
}

export function Input({
  label,
  value,
  onChange,
  placeholder = "",
  type = "text",
  ...props
}) {
  return (
    <label className="field">
      {label && <span className="field-label">{label}</span>}

      <input
        type={type}
        value={value}
        onChange={onChange}
        placeholder={placeholder}
        className="input"
        {...props}
      />
    </label>
  );
}

export function Select({
  label,
  value,
  onChange,
  options = [],
  ...props
}) {
  return (
    <label className="field">
      {label && <span className="field-label">{label}</span>}

      <select
        value={value}
        onChange={onChange}
        className="input"
        {...props}
      >
        {options.map((option) => {
          const item =
            typeof option === "string"
              ? { value: option, label: option }
              : option;

          return (
            <option key={item.value} value={item.value}>
              {item.label}
            </option>
          );
        })}
      </select>
    </label>
  );
}

export function Textarea({
  label,
  value,
  onChange,
  placeholder = "",
  rows = 8,
  ...props
}) {
  return (
    <label className="field">
      {label && <span className="field-label">{label}</span>}

      <textarea
        value={value}
        onChange={onChange}
        placeholder={placeholder}
        rows={rows}
        className="textarea"
        {...props}
      />
    </label>
  );
}

export function Badge({ children, type = "default" }) {
  return <span className={`badge badge-${type}`}>{children}</span>;
}

export function StatCard({ title, value, subtitle, icon }) {
  return (
    <div className="stat-card">
      <div className="stat-icon">{icon}</div>

      <div>
        <div className="stat-title">{title}</div>
        <div className="stat-value">{value}</div>

        {subtitle && (
          <div className="stat-subtitle">
            {subtitle}
          </div>
        )}
      </div>
    </div>
  );
}

export function Loading({ text = "Loading..." }) {
  return (
    <div className="loading">
      <div className="spinner"></div>
      <span>{text}</span>
    </div>
  );
}

export function EmptyState({
  title = "No data found",
  message = "There is nothing to display yet.",
}) {
  return (
    <div className="empty-state">
      <div className="empty-icon">∅</div>
      <h3>{title}</h3>
      <p>{message}</p>
    </div>
  );
}

export function ErrorMessage({ message }) {
  if (!message) return null;

  return (
    <div className="error-message">
      <strong>Error:</strong> {message}
    </div>
  );
}

export function SuccessMessage({ message }) {
  if (!message) return null;

  return (
    <div className="success-message">
      {message}
    </div>
  );
}

export function SectionHeader({
  title,
  subtitle,
  action,
}) {
  return (
    <div className="section-header">
      <div>
        <h2>{title}</h2>

        {subtitle && (
          <p>{subtitle}</p>
        )}
      </div>

      {action && (
        <div className="section-action">
          {action}
        </div>
      )}
    </div>
  );
}