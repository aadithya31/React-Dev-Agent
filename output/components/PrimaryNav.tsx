import { React, useState } from 'react';

export const PrimaryNav: React.FC = () => {
  const [isOpen, setIsOpen] = useState(false);

  const handleToggle = () => {
    // TODO: Implement handleToggle
    setIsOpen(false);
  };

  const handleClose = () => {
    // TODO: Implement handleClose
    setIsOpen(false);
  };


  return (
    <nav className="primary-nav">
    </nav>
  );
};
