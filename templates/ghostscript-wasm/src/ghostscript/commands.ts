import type { PdfPreset } from './types';

/**
 * Sanitizes a user-supplied filename for safe use inside Emscripten MEMFS.
 */
export function sanitizeFileName(name: string): string {
  const base = name.split(/[/\\]/).pop() ?? '';
  const cleaned = base.replace(/[^a-zA-Z0-9._-]/g, '_').replace(/^\.+/, '');
  return cleaned || 'input.pdf';
}

/**
 * Clamps rasterization DPI into a safe browser range [36, 600].
 */
export function clampDpi(dpi: number): number {
  if (!Number.isFinite(dpi)) {
    return 150;
  }
  return Math.min(600, Math.max(36, Math.round(dpi)));
}

/**
 * Formats byte sizes in German locale notation (e.g. "1,25 MB").
 */
export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) {
    return '0 B';
  }
  const units = ['B', 'KB', 'MB', 'GB'];
  const idx = Math.min(
    units.length - 1,
    Math.floor(Math.log(bytes) / Math.log(1024)),
  );
  const value = bytes / 1024 ** idx;
  const formatted = idx === 0 ? String(Math.round(value)) : value.toFixed(2).replace('.', ',');
  return `${formatted} ${units[idx]}`;
}

/**
 * Builds Ghostscript CLI arguments for PDF compression via pdfwrite.
 */
export function buildCompressArgs(
  inputPath: string,
  outputPath: string,
  preset: PdfPreset = 'ebook',
): string[] {
  return [
    '-sDEVICE=pdfwrite',
    '-dCompatibilityLevel=1.4',
    `-dPDFSETTINGS=/${preset}`,
    '-dNOPAUSE',
    '-dQUIET',
    '-dBATCH',
    `-sOutputFile=${outputPath}`,
    inputPath,
  ];
}

/**
 * Builds Ghostscript CLI arguments for rasterizing PDF pages to PNG files.
 */
export function buildRenderPngArgs(
  inputPath: string,
  outputPattern: string,
  dpi = 150,
): string[] {
  const safeDpi = clampDpi(dpi);
  return [
    '-sDEVICE=png16m',
    `-r${safeDpi}`,
    '-dTextAlphaBits=4',
    '-dGraphicsAlphaBits=4',
    '-dNOPAUSE',
    '-dBATCH',
    `-sOutputFile=${outputPattern}`,
    inputPath,
  ];
}

/**
 * Builds Ghostscript CLI arguments for PDF/A-2b conversion.
 */
export function buildPdfaArgs(inputPath: string, outputPath: string): string[] {
  return [
    '-dPDFA=2',
    '-dBATCH',
    '-dNOPAUSE',
    '-dUseCIEColor',
    '-sProcessColorModel=DeviceRGB',
    '-sDEVICE=pdfwrite',
    '-sPDFACompatibilityPolicy=1',
    `-sOutputFile=${outputPath}`,
    inputPath,
  ];
}

/**
 * Builds Ghostscript CLI arguments for PostScript/EPS to PDF conversion.
 */
export function buildPsToPdfArgs(
  inputPath: string,
  outputPath: string,
): string[] {
  return [
    '-sDEVICE=pdfwrite',
    '-dNOPAUSE',
    '-dBATCH',
    '-dEPSCrop',
    `-sOutputFile=${outputPath}`,
    inputPath,
  ];
}

/**
 * Builds Ghostscript CLI arguments for plain-text extraction via txtwrite.
 */
export function buildExtractTextArgs(
  inputPath: string,
  outputPath: string,
): string[] {
  return [
    '-sDEVICE=txtwrite',
    '-dNOPAUSE',
    '-dBATCH',
    '-dQUIET',
    `-sOutputFile=${outputPath}`,
    inputPath,
  ];
}

/**
 * Splits a raw CLI argument string into tokens while preserving quoted segments.
 */
export function parseCustomArgs(raw: string): string[] {
  const tokens: string[] = [];
  let current = '';
  let quote: '"' | "'" | null = null;
  let hasToken = false;

  for (const ch of raw) {
    if (quote) {
      if (ch === quote) {
        quote = null;
      } else {
        current += ch;
      }
      continue;
    }

    if (ch === '"' || ch === "'") {
      quote = ch;
      hasToken = true;
    } else if (/\s/.test(ch)) {
      if (hasToken) {
        tokens.push(current);
        current = '';
        hasToken = false;
      }
    } else {
      current += ch;
      hasToken = true;
    }
  }

  if (hasToken) {
    tokens.push(current);
  }
  return tokens;
}

/**
 * Infers a suitable MIME type from an output filename.
 */
export function inferMimeType(fileName: string): string {
  const lower = fileName.toLowerCase();
  if (lower.endsWith('.pdf')) return 'application/pdf';
  if (lower.endsWith('.png')) return 'image/png';
  if (lower.endsWith('.jpg') || lower.endsWith('.jpeg')) return 'image/jpeg';
  if (lower.endsWith('.txt')) return 'text/plain; charset=utf-8';
  if (lower.endsWith('.ps') || lower.endsWith('.eps')) return 'application/postscript';
  return 'application/octet-stream';
}
