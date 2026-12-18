import type {
  GhostscriptJobInput,
  GhostscriptJobResult,
  WorkerRequestMessage,
  WorkerResponseMessage,
} from './types';

export interface WorkerLike {
  postMessage(message: unknown, transfer?: Transferable[]): void;
  addEventListener(
    type: 'message' | 'error',
    listener: (event: MessageEvent | ErrorEvent) => void,
  ): void;
  terminate(): void;
}

export type WorkerFactory = () => WorkerLike;

interface PendingJob {
  resolve: (result: GhostscriptJobResult) => void;
  reject: (reason: Error) => void;
}

/**
 * Manages a dedicated Web Worker running Ghostscript WebAssembly jobs.
 */
export class GhostscriptClient {
  private worker: WorkerLike | null = null;
  private readonly pending = new Map<string, PendingJob>();
  private readonly workerFactory: WorkerFactory;

  constructor(workerFactory?: WorkerFactory) {
    this.workerFactory =
      workerFactory ??
      (() =>
        new Worker(new URL('./worker.ts', import.meta.url), {
          type: 'module',
        }));
  }

  private ensureWorker(): WorkerLike {
    if (this.worker) {
      return this.worker;
    }

    const worker = this.workerFactory();
    worker.addEventListener('message', (event) => {
      const data = (event as MessageEvent<WorkerResponseMessage>).data;
      if (!data) {
        return;
      }

      if (data.type === 'result') {
        const job = this.pending.get(data.payload.id);
        if (job) {
          this.pending.delete(data.payload.id);
          job.resolve(data.payload);
        }
      } else if (data.type === 'error') {
        const job = this.pending.get(data.id);
        if (job) {
          this.pending.delete(data.id);
          job.reject(new Error(data.error));
        }
      }
    });

    worker.addEventListener('error', (event) => {
      const errEvent = event as ErrorEvent;
      const message =
        errEvent.message || 'Der Ghostscript-Web-Worker wurde unerwartet beendet.';
      for (const [id, job] of this.pending.entries()) {
        this.pending.delete(id);
        job.reject(new Error(message));
      }
      this.worker = null;
    });

    this.worker = worker;
    return worker;
  }

  /**
   * Dispatches a Ghostscript processing job to the Web Worker.
   */
  runJob(input: GhostscriptJobInput): Promise<GhostscriptJobResult> {
    const worker = this.ensureWorker();
    // Clone input bytes so transferring the buffer does not detach the caller's view
    const transferableBytes = input.inputBytes.slice();
    const payload: GhostscriptJobInput = {
      ...input,
      inputBytes: transferableBytes,
    };

    return new Promise<GhostscriptJobResult>((resolve, reject) => {
      this.pending.set(input.id, { resolve, reject });
      const msg: WorkerRequestMessage = { type: 'run', payload };
      worker.postMessage(msg, [transferableBytes.buffer]);
    });
  }

  /**
   * Terminates the underlying Web Worker and rejects pending jobs.
   */
  terminate(): void {
    if (this.worker) {
      this.worker.terminate();
      this.worker = null;
    }
    for (const [id, job] of this.pending.entries()) {
      this.pending.delete(id);
      job.reject(new Error('Ghostscript-Worker wurde beendet.'));
    }
  }
}
