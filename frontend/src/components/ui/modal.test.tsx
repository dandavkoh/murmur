import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { beforeAll, describe, expect, it } from "vitest";
import { Dialog, Sheet } from "./modal";

// jsdom has no <dialog>.showModal(); marking the dialog open is enough for focus behaviour.
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function showModal() {
    this.setAttribute("open", "");
  };
});

function Flow() {
  const [mode, setMode] = useState<"menu" | "rename" | null>(null);
  return (
    <>
      <button type="button" onClick={() => setMode("menu")}>
        trigger
      </button>
      <Sheet open={mode === "menu"} onClose={() => setMode(null)} title="Menu">
        <button type="button" onClick={() => setMode("rename")}>
          rename
        </button>
      </Sheet>
      <Dialog open={mode === "rename"} onClose={() => setMode(null)} title="Rename">
        <input aria-label="title" data-autofocus />
        <button type="button" onClick={() => setMode(null)}>
          cancel
        </button>
      </Dialog>
    </>
  );
}

describe("modal focus", () => {
  it("focuses the data-autofocus input once the dialog is open", async () => {
    render(<Flow />);
    const trigger = screen.getByText("trigger");
    trigger.focus();
    fireEvent.click(trigger);
    fireEvent.click(await screen.findByText("rename"));
    await waitFor(() => expect(screen.getByLabelText("title")).toHaveFocus());
  });

  it("returns focus to the original trigger after a menu -> dialog chain closes", async () => {
    render(<Flow />);
    const trigger = screen.getByText("trigger");
    trigger.focus();
    fireEvent.click(trigger);
    fireEvent.click(await screen.findByText("rename"));
    fireEvent.click(await screen.findByText("cancel"));
    await waitFor(() => expect(trigger).toHaveFocus());
  });
});
