-- Leave earlier imports intact. Match their stored text and cover on reimport.
ALTER TABLE public.books ADD COLUMN source_sha256 VARCHAR(64);
CREATE UNIQUE INDEX uq_books_reader_source ON public.books (user_id, source_sha256);
