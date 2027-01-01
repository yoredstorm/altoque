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

export interface AltoqueDownloaderPlugin {
  download(options: {
    url: string;
    mode?: "auto" | "compact" | "audio";
  }): Promise<NativeDownloadResult>;
  cancel(): Promise<void>;
  cleanup(): Promise<void>;
  getSharedText(): Promise<{ text: string }>;
  addListener(
    eventName: "progress",
    listenerFunc: (event: NativeDownloadProgress) => void,
  ): Promise<PluginListenerHandle>;
  addListener(
    eventName: "share",
    listenerFunc: (event: { text: string }) => void,
  ): Promise<PluginListenerHandle>;
}

export const AltoqueDownloader = registerPlugin<AltoqueDownloaderPlugin>("AltoqueDownloader");
