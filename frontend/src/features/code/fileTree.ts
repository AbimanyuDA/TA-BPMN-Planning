import { type Service, serviceOfPath } from "@/features/plans/services";

export { serviceOfPath };

export type FileStatus = "same" | "new" | "changed" | "removed";

export interface TodayFile {
  path: string;
  layer: string;
}

export interface PlannedFile {
  path: string;
  action: "CREATE" | "MODIFY" | "DELETE";
  layer: string;
}

export interface TreeNode {
  name: string;
  path: string;
  /** Empty for a file. */
  children: TreeNode[];
  isFile: boolean;
  status: FileStatus;
}

const STATUS: Record<PlannedFile["action"], FileStatus> = { CREATE: "new", MODIFY: "changed", DELETE: "removed" };

/**
 * The folder tree of the code as it is today, with what a plan does to it laid over: files the
 * plan creates are added, the ones it changes or removes are marked. With a service, only that
 * service's files are kept.
 */
export function buildTree(today: TodayFile[], planned: PlannedFile[], service?: Service): TreeNode {
  const files = new Map<string, { layer: string; status: FileStatus }>();
  for (const f of today) files.set(f.path, { layer: f.layer, status: "same" });
  for (const p of planned) {
    const known = files.get(p.path);
    // A plan that "changes" a file the index does not have is creating it in effect.
    const status = known ? STATUS[p.action] : p.action === "DELETE" ? "removed" : "new";
    files.set(p.path, { layer: known?.layer ?? p.layer, status });
  }
  const root: TreeNode = { name: "", path: "", children: [], isFile: false, status: "same" };
  for (const [path, file] of files) {
    if (service && serviceOfPath(path, file.layer) !== service) continue;
    insert(root, path.split("/"), file.status);
  }
  return sort(root);
}

function insert(root: TreeNode, parts: string[], status: FileStatus): void {
  let node = root;
  parts.forEach((name, index) => {
    const isFile = index === parts.length - 1;
    let child = node.children.find((c) => c.name === name && c.isFile === isFile);
    if (!child) {
      child = {
        name,
        path: parts.slice(0, index + 1).join("/"),
        children: [],
        isFile,
        status: isFile ? status : "same",
      };
      node.children.push(child);
    }
    node = child;
  });
}

function sort(node: TreeNode): TreeNode {
  const children = [...node.children]
    .map(sort)
    .sort((a, b) => Number(a.isFile) - Number(b.isFile) || a.name.localeCompare(b.name));
  return { ...node, children };
}

export function countChanges(node: TreeNode): Record<Exclude<FileStatus, "same">, number> {
  if (node.isFile) {
    return {
      new: Number(node.status === "new"),
      changed: Number(node.status === "changed"),
      removed: Number(node.status === "removed"),
    };
  }
  return node.children.map(countChanges).reduce(
    (sum, c) => ({ new: sum.new + c.new, changed: sum.changed + c.changed, removed: sum.removed + c.removed }),
    { new: 0, changed: 0, removed: 0 },
  );
}

/** Only the folders and files on the way to something that changes. */
export function onlyChanges(node: TreeNode): TreeNode | null {
  if (node.isFile) return node.status === "same" ? null : node;
  const children = node.children.map(onlyChanges).filter((c): c is TreeNode => c !== null);
  return children.length > 0 || node.path === "" ? { ...node, children } : null;
}
