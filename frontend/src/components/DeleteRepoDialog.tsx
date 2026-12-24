import * as Dialog from "@radix-ui/react-dialog";
import { AlertTriangle, X } from "lucide-react";
import type { RepositoryResponse } from "../types/api";

interface DeleteRepoDialogProps {
  repository: RepositoryResponse | null;
  isDeleting: boolean;
  onCancel: () => void;
  onConfirm: (repository: RepositoryResponse) => void;
}

export function DeleteRepoDialog({
  repository,
  isDeleting,
  onCancel,
  onConfirm,
}: DeleteRepoDialogProps) {
  return (
    <Dialog.Root
      open={Boolean(repository)}
      onOpenChange={(open) => {
        if (!open) onCancel();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
        <Dialog.Content className="fixed left-1/2 top-[24vh] z-50 w-[min(420px,calc(100vw-32px))] -translate-x-1/2 rounded-md border border-border bg-surface p-4 text-text">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-start gap-2.5">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-danger" />
              <div>
                <Dialog.Title className="text-[14px] font-semibold">
                  Delete repository
                </Dialog.Title>
                <Dialog.Description className="mt-1 text-[12px] text-text-secondary">
                  This removes{" "}
                  <span className="font-medium text-text">{repository?.name}</span>{" "}
                  from MySQL, deletes its Qdrant vectors, and removes chat history
                  scoped to this repository.
                </Dialog.Description>
              </div>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                aria-label="Close delete dialog"
                className="rounded-sm p-1 text-text-muted hover:bg-hover hover:text-text"
              >
                <X className="h-4 w-4" />
              </button>
            </Dialog.Close>
          </div>

          <div className="mt-4 flex justify-end gap-2">
            <button
              type="button"
              onClick={onCancel}
              disabled={isDeleting}
              className="rounded-sm border border-border px-3 py-1.5 text-[12px] text-text-secondary hover:bg-hover hover:text-text"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={isDeleting || !repository}
              onClick={() => repository && onConfirm(repository)}
              className="rounded-sm bg-danger px-3 py-1.5 text-[12px] font-medium text-white hover:opacity-90 disabled:opacity-50"
            >
              {isDeleting ? "Deleting..." : "Delete"}
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
