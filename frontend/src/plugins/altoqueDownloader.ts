import { registerPlugin, type PluginListenerHandle } from "@capacitor/core";

export type NativeDownloadProgress = {
  message: string;
  percent: number | null;
};

export type NativeDownloadFile = {
  path: string;
  webPath: string;
  filename: string;
  mimeType: string;
  size: number;
  poster?: string;
};

export type NativeDownloadResult = {
  files: NativeDownloadFile[];
};

export type HapticPattern = "tap" | "start" | "progress" | "success" | "error" | "partial";

export interface AltoqueDownloaderPlugin {
  download(options: {
    url: string;
    mode?: "auto" | "compact" | "audio" | "gif" | "frame" | "photos" | "ephemeral";
  }): Promise<NativeDownloadResult>;
  cancel(): Promise<void>;
  cleanup(): Promise<void>;
  getSharedText(): Promise<{ text: string }>;
  getLaunchAction(): Promise<{ action: string }>;
  resolveUrl(options: { url: string }): Promise<{ url: string }>;
  startRelay(): Promise<{ url: string; seconds: number }>;
  stopRelay(): Promise<void>;
  isBubbleEnabled(): Promise<{ enabled: boolean }>;
  openOverlaySettings(): Promise<void>;
  openLiveUpdatesSettings(): Promise<void>;
  ensureNotificationPermission(): Promise<{ granted: boolean }>;
  haptic(options: { pattern: HapticPattern }): Promise<void>;
  addListener(
    eventName: "progress",
    listenerFunc: (event: NativeDownloadProgress) => void,
  ): Promise<PluginListenerHandle>;
  addListener(
    eventName: "share",
    listenerFunc: (event: { text: string }) => void,
  ): Promise<PluginListenerHandle>;
  addListener(
    eventName: "launch",
    listenerFunc: (event: { action: string }) => void,
  ): Promise<PluginListenerHandle>;
}

export const AltoqueDownloader = registerPlugin<AltoqueDownloaderPlugin>("AltoqueDownloader");
