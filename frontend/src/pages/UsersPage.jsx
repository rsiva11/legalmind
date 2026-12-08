import { useEffect, useState } from "react";
import { listUsers, updateUserRole } from "../api/governance";
import { useAuth } from "../context/AuthContext";

export default function UsersPage() {
  const { user: currentUser } = useAuth();
  const [users, setUsers] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    listUsers().then(setUsers).catch((err) => setError(err.message));
  }, []);

  async function handleRoleChange(userId, newRole, isActive) {
    setError("");
    try {
      const updated = await updateUserRole(userId, { role: newRole, is_active: isActive });
      setUsers((prev) => prev.map((u) => (u.user_id === userId ? updated : u)));
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="max-w-5xl space-y-5">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">User Management</h1>
        <p className="text-sm text-slate-600 mt-1">Assign roles and manage account access.</p>
      </div>

      {error && (
        <div className="rounded-lg bg-rose-50 border border-rose-200 p-3 text-sm text-rose-700">
          {error}
        </div>
      )}

      <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs text-slate-500">
            <tr>
              <th className="px-5 py-3">User</th>
              <th className="px-5 py-3">Email</th>
              <th className="px-5 py-3">Role</th>
              <th className="px-5 py-3">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {users.map((u) => (
              <tr key={u.user_id}>
                <td className="px-5 py-3 font-medium text-slate-900">{u.full_name}</td>
                <td className="px-5 py-3 text-slate-600">{u.email}</td>
                <td className="px-5 py-3">
                  <select
                    value={u.role}
                    disabled={u.user_id === currentUser?.user_id}
                    onChange={(e) => handleRoleChange(u.user_id, e.target.value, u.is_active)}
                    className="rounded border border-slate-300 px-2 py-1 text-xs bg-white disabled:bg-slate-100"
                  >
                    <option value="user">user</option>
                    <option value="reviewer">reviewer</option>
                    <option value="senior">senior</option>
                  </select>
                </td>
                <td className="px-5 py-3">
                  <button
                    disabled={u.user_id === currentUser?.user_id}
                    onClick={() => handleRoleChange(u.user_id, u.role, !u.is_active)}
                    className={`px-2.5 py-1 rounded text-xs font-medium ${
                      u.is_active
                        ? "bg-emerald-50 text-emerald-700"
                        : "bg-slate-100 text-slate-500"
                    } disabled:opacity-50`}
                  >
                    {u.is_active ? "Active" : "Inactive"}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}