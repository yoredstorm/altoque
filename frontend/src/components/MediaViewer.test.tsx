import { render, screen, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import MediaViewer, { QueueViewer } from "./MediaViewer";
import MediaStack from "./MediaStack";
import type { DownloadPart } from "../lib/download";

beforeEach(() => {
  if (!HTMLDialogElement.prototype.showModal) {
    Object.defineProperty(HTMLDialogElement.prototype, "showModal", {
      configurable: true,
      value: function (this: HTMLDialogElement) {
        this.setAttribute("open", "");
      },
    });
    Object.defineProperty(HTMLDialogElement.prototype, "close", {
      configurable: true,
      value: function (this: HTMLDialogElement) {
        this.removeAttribute("open");
      },
    });
  }
});
afterEach(() => vi.restoreAllMocks());
const first: DownloadPart = {
  filename: "foto-01.jpg",
  size: 3,
  type: "image/jpeg",
  blob: new Blob(["one"], { type: "image/jpeg" }),
};
const second: DownloadPart = {
  filename: "foto-03.jpg",
  size: 3,
  type: "image/jpeg",
  blob: new Blob(["two"], { type: "image/jpeg" }),
};

it("keeps the idle artwork decorative and enables the completed preview", async () => {
  const open = vi.fn();
  const { rerender } = render(<MediaStack />);
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
  rerender(<MediaStack items={[first]} onOpen={open} />);
  await userEvent.click(screen.getByRole("button", { name: "Abrir vista previa" }));
  expect(open).toHaveBeenCalledOnce();
});

it("navigates recovered photos, zooms and presents the missing positions", async () => {
  const retry = vi.fn();
  vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:test");
  vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
  render(<MediaViewer items={[first, second]} partial missing={[2]} retry={retry} close={() => {}} />);
  expect(screen.getByText("Fotos faltantes: 2")).toBeInTheDocument();
  expect(screen.getByRole("img", { name: first.filename })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Siguiente" }));
  expect(screen.getByRole("img", { name: second.filename })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Ampliar" }));
  expect(screen.getByRole("button", { name: "Reducir" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Seleccionar" }));
  expect(screen.getByRole("button", { name: "Guardar (1)" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Recuperar faltantes" }));
  expect(retry).toHaveBeenCalledOnce();
});

it("shows a large file poster without claiming local playback or save", () => {
  render(
    <MediaViewer
      items={[
        {
          filename: "clip.mp4",
          size: 20_000_000,
          type: "video/mp4",
          poster: "data:image/jpeg;base64,YQ==",
        },
      ]}
      missing={[]}
      partial={false}
      close={() => {}}
    />,
  );
  expect(screen.getByRole("img", { name: "Miniatura de clip.mp4" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Guardar" })).not.toBeInTheDocument();
  expect(screen.getByText(/entregado al navegador/)).toBeInTheDocument();
});

it("displays the current job and its queue without exposing links", () => {
  const close = vi.fn();
  render(<QueueViewer active="Instagram" waiting={["TikTok", "X"]} percent={42} close={close} />);
  expect(screen.getByText("42%")).toBeInTheDocument();
  expect(screen.getAllByText("En espera")).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: "Cerrar" }));
  expect(close).toHaveBeenCalledOnce();
});

it("uses the native media controls for audio and video", () => {
  vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:media");
  vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
  const items = [
    {
      filename: "clip.mp4",
      type: "video/mp4",
      size: 5,
      blob: new Blob(["video"], { type: "video/mp4" }),
    },
    {
      filename: "audio.m4a",
      type: "audio/mp4",
      size: 5,
      blob: new Blob(["audio"], { type: "audio/mp4" }),
    },
  ];
  const { container } = render(
    <MediaViewer items={items} missing={[]} partial={false} close={() => {}} />,
  );
  expect(container.querySelector("video[controls]")).not.toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Siguiente" }));
  expect(container.querySelector("audio[controls]")).not.toBeNull();
  expect(container.querySelector("video")).toBeNull();
});
