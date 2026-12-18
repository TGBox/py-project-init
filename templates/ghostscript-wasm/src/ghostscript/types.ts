export type GhostscriptOperation =
  | 'compress'
  | 'render-png'
  | 'extract-text'
  | 'pdfa'
  | 'ps-to-pdf'
  | 'custom';

export type PdfPreset = 'screen' | 'ebook' | 'printer' | 'prepress' | 'default';

export interface GhostscriptJobInput {
  id: string;
  operation: GhostscriptOperation;
  fileName: string;
  inputBytes: Uint8Array;
  preset?: PdfPreset;
  dpi?: number;
  customArgs?: string;
}

export interface GhostscriptOutputFile {
  name: string;
  mimeType: string;
  data: Uint8Array;
}

export interface GhostscriptJobResult {
  id: string;
  exitCode: number;
  stdout: string;
  stderr: string;
  outputFiles: GhostscriptOutputFile[];
  extractedText?: string;
  durationMs: number;
}

export type WorkerRequestMessage = {
  type: 'run';
  payload: GhostscriptJobInput;
};

export type WorkerResponseMessage =
  | {
      type: 'result';
      payload: GhostscriptJobResult;
    }
  | {
      type: 'error';
      id: string;
      error: string;
    };
