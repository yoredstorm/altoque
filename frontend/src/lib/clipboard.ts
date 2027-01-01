import { Clipboard } from "@capacitor/clipboard";
import { isNativeApp } from "./native";

export async function readClipboardText(): Promise<string> {
  if (isNativeApp()) {
    const result = await Clipboard.read();
    return result.value ?? "";
  }
  if (!navigator.clipboard?.readText) {
    throw new Error("clipboard unavailable");
  }
  return navigator.clipboard.readText();
}
