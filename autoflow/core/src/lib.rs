pub mod engine;
pub mod files;
pub mod model;
pub mod network;
pub mod scheduler;
pub mod store;

pub type Result<T> = std::result::Result<T, String>;
