const executionStatuses = {
  open: label('Abierta', 'Open'),
  claimed: label('Reclamada', 'Claimed'),
  in_progress: label('En curso', 'In progress'),
  review: label('En revisión', 'In review'),
  changes: label('Cambios solicitados', 'Changes requested'),
  approved: label('Aprobada', 'Approved'),
  blocked: label('Bloqueada', 'Blocked'),
  done: label('Terminada', 'Done'),
  dropped: label('Descartada', 'Dropped'),
};

export function agoraTaskStatus(value) {
  return executionStatuses[value] || value || label('Estado no disponible', 'Status unavailable');
}
