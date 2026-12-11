function indexFolders(folders) {
  return new Map(folders.map(folder => [folder.id, folder]));
}

function pathFor(index, folderId) {
  const path = [];
  const visited = new Set();
  for (let folder = index.get(folderId); folder; folder = index.get(folder.parentId)) {
    if (visited.has(folder.id)) return null;
    visited.add(folder.id);
    path.push(folder);
  }
  return path.reverse();
}

export function getFolderPath(folders, folderId) {
  const index = indexFolders(folders);
  // A folder from a broken chain is still accessible from the root.
  return pathFor(index, folderId) ?? [index.get(folderId)];
}

export function getChildFolders(folders, parentId) {
  const index = indexFolders(folders);
  const parent = index.get(parentId);
  return folders.filter(folder => pathFor(index, folder.id)?.at(-2) === parent);
}

export function getNotesInFolder(notes, folders, folderId) {
  const index = indexFolders(folders);
  const folder = index.get(folderId);
  return notes.filter(note => index.get(note.folderId) === folder);
}

export function getFolderDestinations(folders, folderId = null) {
  const index = indexFolders(folders);
  return folders.filter(folder => {
    const path = pathFor(index, folder.id);
    return path && !path.some(ancestor => ancestor.id === folderId);
  });
}

function withFolders(state, workspaceId, noteFolders) {
  return {
    ...state,
    workspaces: state.workspaces.map(workspace =>
      workspace.id === workspaceId ? { ...workspace, noteFolders } : workspace),
  };
}

export function moveFolder(state, workspaceId, folderId, destinationId) {
  const folders = state.workspaces.find(workspace => workspace.id === workspaceId)?.noteFolders || [];
  const folder = folders.find(item => item.id === folderId);
  const parentId = destinationId || undefined;
  const destinationPath = parentId && pathFor(indexFolders(folders), parentId);
  if (!folder || (folder.parentId || undefined) === parentId ||
      (parentId && (!destinationPath?.length || destinationPath.some(ancestor => ancestor.id === folderId)))) {
    return state;
  }
  return withFolders(state, workspaceId, folders.map(item =>
    item === folder ? { ...item, parentId } : item));
}

export function moveNote(state, workspaceId, noteId, destinationId) {
  const workspace = state.workspaces.find(item => item.id === workspaceId);
  const note = state.notes.find(item => item.id === noteId && item.workspaceId === workspaceId);
  const folderId = destinationId || undefined;
  const destinationPath = folderId && pathFor(indexFolders(workspace?.noteFolders || []), folderId);
  if (!workspace || !note || (note.folderId || undefined) === folderId ||
      (folderId && !destinationPath?.length)) return state;
  return { ...state, notes: state.notes.map(item => item === note ? { ...item, folderId } : item) };
}

export function deleteFolder(state, workspaceId, folderId) {
  const folders = state.workspaces.find(workspace => workspace.id === workspaceId)?.noteFolders || [];
  if (!folders.some(folder => folder.id === folderId)) return state;
  const parentId = pathFor(indexFolders(folders), folderId)?.at(-2)?.id;
  const remaining = folders.filter(folder => folder.id !== folderId).map(folder =>
    folder.parentId === folderId ? { ...folder, parentId } : folder);
  return {
    ...withFolders(state, workspaceId, remaining),
    notes: state.notes.map(note => note.workspaceId === workspaceId && note.folderId === folderId
      ? { ...note, folderId: parentId }
      : note),
  };
}
