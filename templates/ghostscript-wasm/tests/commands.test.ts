import { describe, expect, it } from 'vitest';
import {
  buildCompressArgs,
  buildExtractTextArgs,
  buildPdfaArgs,
  buildPsToPdfArgs,
  buildRenderPngArgs,
  clampDpi,
  formatBytes,
  inferMimeType,
  parseCustomArgs,
  sanitizeFileName,
} from '../src/ghostscript/commands';

describe('Ghostscript commands & helpers', () => {
  it('sanitizes filenames against traversal and unsafe characters', () => {
    expect(sanitizeFileName('../../mein bericht (final).pdf')).toBe(
      'mein_bericht__final_.pdf',
    );
    expect(sanitizeFileName('...hidden')).toBe('hidden');
    expect(sanitizeFileName('')).toBe('input.pdf');
  });

  it('clamps DPI into safe browser boundaries', () => {
    expect(clampDpi(10)).toBe(36);
    expect(clampDpi(1200)).toBe(600);
    expect(clampDpi(200)).toBe(200);
    expect(clampDpi(Number.NaN)).toBe(150);
  });

  it('formats byte sizes cleanly', () => {
    expect(formatBytes(0)).toBe('0 B');
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(1024 * 1024)).toBe('1,00 MB');
  });

  it('builds valid Ghostscript arguments for all operations', () => {
    expect(buildCompressArgs('/work/in.pdf', '/work/out.pdf', 'screen')).toEqual([
      '-sDEVICE=pdfwrite',
      '-dCompatibilityLevel=1.4',
      '-dPDFSETTINGS=/screen',
      '-dNOPAUSE',
      '-dQUIET',
      '-dBATCH',
      '-sOutputFile=/work/out.pdf',
      '/work/in.pdf',
    ]);

    expect(buildRenderPngArgs('/work/in.pdf', '/work/p-%d.png', 200)).toContain(
      '-r200',
    );
    expect(buildPdfaArgs('/work/in.pdf', '/work/pdfa.pdf')).toContain(
      '-dPDFA=2',
    );
    expect(buildPsToPdfArgs('/work/in.ps', '/work/out.pdf')).toContain(
      '-dEPSCrop',
    );
    expect(buildExtractTextArgs('/work/in.pdf', '/work/out.txt')).toContain(
      '-sDEVICE=txtwrite',
    );
  });

  it('parses quoted custom CLI arguments and infers MIME types', () => {
    expect(
      parseCustomArgs('-sDEVICE=pdfwrite -sOutputFile="my out.pdf" input.pdf'),
    ).toEqual(['-sDEVICE=pdfwrite', '-sOutputFile=my out.pdf', 'input.pdf']);
    expect(inferMimeType('page-1.png')).toBe('image/png');
    expect(inferMimeType('doc.pdf')).toBe('application/pdf');
    expect(inferMimeType('notes.txt')).toBe('text/plain; charset=utf-8');
  });
});
