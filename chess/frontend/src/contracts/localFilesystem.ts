export interface LocalFilesystemAuthoritativeApplicationArtifactFileBlobStore {
  open_text_for_read(path: string): Promise<ReadableStream<string>>;

  open_binary_for_read(path: string): Promise<ReadableStream<Uint8Array>>;

  list_files(directory: string): Promise<readonly string[]>;

  write_bytes(path: string, content: Uint8Array): Promise<void>;

  write_utf8(path: string, content: string): Promise<void>;
}
