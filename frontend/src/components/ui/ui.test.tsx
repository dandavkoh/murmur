import { render, screen } from "@testing-library/react";
import "../../lib/i18n";
import { speakerSlot } from "../../lib/speaker-colors";
import { Button } from "./button";
import { Input } from "./input";
import { ProgressRing } from "./progress-ring";
import { StatusChip } from "./status-chip";

it("maps speaker labels to a stable palette slot that wraps after eight", () => {
  expect(speakerSlot("A")).toBe(1);
  expect(speakerSlot("b")).toBe(2);
  expect(speakerSlot("I")).toBe(1);
});

it("disables a loading button and marks it busy", () => {
  render(<Button loading>Save</Button>);
  const button = screen.getByRole("button", { name: "Save" });
  expect(button).toBeDisabled();
  expect(button).toHaveAttribute("aria-busy", "true");
});

it("links label, hint and error to the input", () => {
  render(<Input label="Email" error="Enter a complete address." />);
  const input = screen.getByLabelText("Email");
  expect(input).toHaveAttribute("aria-invalid", "true");
  expect(input).toHaveAccessibleDescription("Enter a complete address.");
});

it("translates the meeting status", () => {
  render(<StatusChip status="transcribing" />);
  expect(screen.getByText("Transcribing")).toBeInTheDocument();
});

it("exposes progress as a named progressbar", () => {
  render(<ProgressRing value={0.5} label="Progress" />);
  expect(screen.getByRole("progressbar", { name: "Progress" })).toHaveAttribute(
    "aria-valuenow",
    "50",
  );
});
