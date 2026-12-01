// Mock mode entry point, loaded only by main.tsx in `vite --mode mock`.

import { setTransport } from "../api/api";
import { installControls } from "./controls";
import { MOCK_MARKER } from "./fixtures";
import { mockTransport } from "./transport";

export function installMocks(): void {
  setTransport(mockTransport);
  installControls();
  document.documentElement.dataset.mock = MOCK_MARKER;
}
