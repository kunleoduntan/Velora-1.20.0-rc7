/** Bound rendered shortcuts without restricting the authorised catalogue. */
export function directoryPage<T extends {name:string}>(items:T[], query:string, requested:number, size=12) {
  const needle=query.trim().toLocaleLowerCase();
  const matches=items.filter(item=>item.name.toLocaleLowerCase().includes(needle));
  const pages=Math.max(1,Math.ceil(matches.length/size));
  const page=Math.max(0,Math.min(requested,pages-1));
  return {items:matches.slice(page*size,(page+1)*size),matches:matches.length,pages,page};
}
