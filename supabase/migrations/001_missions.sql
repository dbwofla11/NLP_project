-- A user can access only records belonging to their own Supabase Auth identity.
create table if not exists public.missions (
  id bigint generated always as identity primary key,
  user_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  mission text not null check (char_length(trim(mission)) between 1 and 200),
  note text not null check (char_length(trim(note)) between 1 and 1000),
  created_at timestamptz not null default now()
);
alter table public.missions enable row level security;
revoke all on table public.missions from anon, authenticated;
grant select, insert, delete on table public.missions to authenticated;
grant usage on sequence public.missions_id_seq to authenticated;
create policy "Users read their own missions" on public.missions for select to authenticated
  using ((select auth.uid()) is not null and (select auth.uid()) = user_id);
create policy "Users create their own missions" on public.missions for insert to authenticated
  with check ((select auth.uid()) is not null and (select auth.uid()) = user_id);
create policy "Users delete their own missions" on public.missions for delete to authenticated
  using ((select auth.uid()) is not null and (select auth.uid()) = user_id);
