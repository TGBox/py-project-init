import { describe, expect, it, vi } from 'vitest';
import { GhostscriptClient, type WorkerLike } from '../src/ghostscript/client';
import type { WorkerRequestMessage, WorkerResponseMessage } from '../src/ghostscript/types';

class MockWorker implements WorkerLike {
  private listeners = new Map<string, Array<(event: MessageEvent | ErrorEvent) => void>>();
  public readonly terminated = vi.fn();
  public lastTransfer: Transferable[] | undefined;

  addEventListener(
    type: 'message' | 'error',
    listener: (event: MessageEvent | ErrorEvent) => void,
  ): void {
    const existing = this.listeners.get(type) ?? [];
    existing.push(listener);
    this.listeners.set(type, existing);
  }

  postMessage(message: unknown, transfer?: Transferable[]): void {
    this.lastTransfer = transfer;
    const req = message as WorkerRequestMessage;
    const response: WorkerResponseMessage =
      req.payload.fileName === 'broken.pdf'
        ? {
            type: 'error',
            id: req.payload.id,
            error: 'Ungültiges PDF-Dokument',
          }
        : {
            type: 'result',
            payload: {
              id: req.payload.id,
              exitCode: 0,
              stdout: 'ok',
              stderr: '',
              outputFiles: [
                {
                  name: 'out.pdf',
                  mimeType: 'application/pdf',
                  data: new Uint8Array([1, 2, 3]),
                },
              ],
              durationMs: 12,
            },
          };

    queueMicrotask(() => {
      for (const fn of this.listeners.get('message') ?? []) {
        fn({ data: response } as MessageEvent);
      }
    });
  }

  terminate(): void {
    this.terminated();
  }
}

describe('GhostscriptClient', () => {
  it('dispatches jobs to the worker and returns results without detaching caller input', async () => {
    const mockWorker = new MockWorker();
    const client = new GhostscriptClient(() => mockWorker);
    const input = new Uint8Array([37, 80, 68, 70]);

    const result = await client.runJob({
      id: 'job-1',
      operation: 'compress',
      fileName: 'sample.pdf',
      inputBytes: input,
      preset: 'ebook',
    });

    expect(result.exitCode).toBe(0);
    expect(result.outputFiles).toHaveLength(1);
    expect(mockWorker.lastTransfer).toHaveLength(1);
    expect(input.byteLength).toBe(4);

    client.terminate();
    expect(mockWorker.terminated).toHaveBeenCalledTimes(1);
  });

  it('rejects when worker reports an error', async () => {
    const mockWorker = new MockWorker();
    const client = new GhostscriptClient(() => mockWorker);

    await expect(
      client.runJob({
        id: 'job-err',
        operation: 'compress',
        fileName: 'broken.pdf',
        inputBytes: new Uint8Array([0]),
      }),
    ).rejects.toThrow('Ungültiges PDF-Dokument');
  });
});
