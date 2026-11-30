export const ROLES = {
  ADMIN: "ADMIN",
  DISPATCHER: "DISPATCHER",
  ANALYST: "ANALYST",
  VIEWER: "VIEWER",
};

export const canManageOperations = (role) =>
  role === ROLES.ADMIN || role === ROLES.DISPATCHER;

export const canAnalyze = (role) =>
  [ROLES.ADMIN, ROLES.DISPATCHER, ROLES.ANALYST].includes(role);

export const canManageUsers = (role) => role === ROLES.ADMIN;

export const canTriggerIngestion = (role) => role === ROLES.ADMIN;

export const canDeleteRecords = (role) => role === ROLES.ADMIN;
